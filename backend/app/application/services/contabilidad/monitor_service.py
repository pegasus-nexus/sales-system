"""Monitor contable: ¿los libros dicen lo mismo que la operación?

En MongoDB nada impide que falte un asiento, que alguien edite un documento a
mano o que dos colecciones se contradigan. Este servicio lo comprueba cada día
y a pedido. Solo lee: informa el problema, nunca lo "arregla" por su cuenta.
"""
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from bson import ObjectId

from app.application.services.contabilidad.posting_service import (
    PostingService,
    gestion_de,
)
from app.domain.models.contabilidad import (
    CuentaContable,
    HallazgoContable,
    RevisionContable,
    RolContable as R,
    SeveridadHallazgo as S,
    TipoCuenta,
    TipoDiario,
)
from app.domain.repositories.contabilidad_repository import (
    AsientoContableRepository,
    ConfigContableRepository,
    CuentaContableRepository,
)
from app.domain.uow.base_uow import BaseUnitOfWork
from app.utils.date_utils import now_bolivia

logger = logging.getLogger("contabilidad.monitor")

CERO = Decimal("0")
TOLERANCIA = Decimal("0.05")  # redondeos entre módulos
TOLERANCIA_INVENTARIO = Decimal("1.00")
DIAS_POR_DEFECTO = 35
DIAS_QR_VIEJO = 3
HORA_REVISION = 3  # hora de Bolivia: sin ventas
MAX_EJEMPLOS = 10


def _d(v) -> Decimal:
    if v is None:
        return CERO
    return v.to_decimal() if hasattr(v, "to_decimal") else Decimal(str(v))


def _ref(doc_id) -> str:
    return f"#{str(doc_id)[-6:].upper()}"


def _utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


@dataclass(frozen=True)
class Documento:
    """Un tipo de operación que debe tener exactamente un asiento vigente."""

    nombre: str
    referencia: str
    coleccion: str
    filtro: dict
    campos: list[str]
    monto: Callable[[dict], Decimal]
    anulado: Callable[[dict], bool]
    fecha: str | None = None


DOCUMENTOS = [
    Documento(
        "ventas", "VENTA", "sales", {}, ["total", "anulada", "created_at"],
        lambda d: _d(d.get("total")), lambda d: bool(d.get("anulada")), "created_at",
    ),
    Documento(
        "compras", "COMPRA", "purchase_receptions", {"es_historico": {"$ne": True}}, ["total_real", "estado"],
        lambda d: _d(d.get("total_real")), lambda d: d.get("estado") == "ANULADA",
    ),
    Documento(
        "abonos de clientes", "ABONO", "transacciones_credito", {"tipo": "ABONO", "sale_id": None}, ["monto", "anulada"],
        lambda d: _d(d.get("monto")), lambda d: bool(d.get("anulada")),
    ),
    Documento(
        "gastos de caja", "CAJA", "caja_movimientos", {"subtipo": "GASTO", "tipo": "EGRESO", "sale_id": None}, ["monto"],
        lambda d: _d(d.get("monto")), lambda d: False,
    ),
    Documento(
        "arqueos de caja", "ARQUEO", "caja_sesiones", {"estado": "CERRADA", "monto_diferencia": {"$ne": None}},
        ["monto_diferencia"], lambda d: abs(_d(d.get("monto_diferencia"))), lambda d: False,
    ),
]


@dataclass
class _Contexto:
    tenant_id: str
    dias: int
    cuentas: list[CuentaContable]
    roles: dict[str, str]
    inicio: datetime | None
    hallazgos: list[HallazgoContable] = field(default_factory=list)

    def ids_rol(self, rol: R) -> list[str]:
        codigo = self.roles.get(rol.value)
        return [str(c.id) for c in self.cuentas if c.codigo == codigo]

    def agregar(self, codigo: str, severidad: S, titulo: str, detalle: str, cantidad: int = 1,
                diferencia: Decimal | None = None, ejemplos: list[str] | None = None) -> None:
        self.hallazgos.append(HallazgoContable(
            codigo=codigo, severidad=severidad, titulo=titulo, detalle=detalle, cantidad=cantidad,
            diferencia=diferencia.quantize(Decimal("0.01")) if diferencia is not None else None,
            ejemplos=(ejemplos or [])[:MAX_EJEMPLOS],
        ))


class MonitorContableService:
    def __init__(
        self,
        cuentas: CuentaContableRepository,
        config: ConfigContableRepository,
        asientos: AsientoContableRepository,
        posting: PostingService,
        control,
        uow_factory: Callable[[], BaseUnitOfWork],
    ):
        self._cuentas = cuentas
        self._config = config
        self._asientos = asientos
        self._posting = posting
        self._control = control
        self._uow_factory = uow_factory

    # ── Entradas ────────────────────────────────────────────────────────────
    async def revisar(self, tenant_id: str, solicitada_por: str | None, dias: int = DIAS_POR_DEFECTO) -> RevisionContable:
        revision = await self._control.crear_revision(RevisionContable(
            tenant_id=tenant_id, dia=now_bolivia().strftime("%Y-%m-%d"), solicitada_por=solicitada_por,
        ))
        return await self._ejecutar(revision, dias)

    async def revisar_automatica(self, tenant_id: str) -> RevisionContable | None:
        """Una por día y empresa, aunque haya varios servidores. None si no tocaba."""
        ahora = datetime.now(UTC)
        revision = await self._control.reservar_automatica(
            RevisionContable(tenant_id=tenant_id, dia=now_bolivia().strftime("%Y-%m-%d"), automatica=True, created_at=ahora),
            vencida_antes_de=ahora - timedelta(hours=1),
        )
        return await self._ejecutar(revision, DIAS_POR_DEFECTO) if revision else None

    async def revisar_todas(self) -> list[RevisionContable]:
        if now_bolivia().hour < HORA_REVISION:
            return []
        hechas = []
        for tenant_id in await self._control.tenants_con_contabilidad():
            try:
                revision = await self.revisar_automatica(tenant_id)
            except Exception:
                logger.exception("Falló la revisión contable automática")
                continue
            if revision:
                hechas.append(revision)
        return hechas

    async def historial(self, tenant_id: str, limite: int = 15) -> list[RevisionContable]:
        return await self._control.revisiones(tenant_id, limite)

    # ── Ejecución ───────────────────────────────────────────────────────────
    async def _ejecutar(self, revision: RevisionContable, dias: int) -> RevisionContable:
        controles: list[tuple[str, Callable[[_Contexto], Awaitable[None]]]] = [
            ("Índices que impiden duplicados", self._indices),
            ("Cadena y numeración de los diarios", self._cadenas),
            ("Libro mayor contra libro diario", self._mayor),
            ("Operaciones con su asiento", self._documentos),
            ("Clientes, proveedores, inventario y QR contra el libro", self._auxiliares),
            ("Pendientes por revisar", self._pendientes),
        ]
        try:
            config = await self._config.obtener(revision.tenant_id)
            ctx = _Contexto(
                tenant_id=revision.tenant_id, dias=dias,
                cuentas=await self._cuentas.listar(revision.tenant_id, incluir_inactivas=True),
                roles=dict(config.cuentas_por_rol) if config else {},
                inicio=await self._control.inicio_del_libro(revision.tenant_id),
            )
            for nombre, control in controles:
                try:
                    await control(ctx)
                    revision.controles.append(nombre)
                except Exception:
                    # Un control roto no debe ocultar lo que encontraron los demás, ni pasar por "todo bien".
                    logger.exception("Control contable fallido: %s", nombre)
                    ctx.agregar("CONTROL_FALLIDO", S.CRITICO, f"No se pudo revisar: {nombre}",
                                "El control falló y no hay resultado. Vuelve a ejecutar la revisión.")
            revision.hallazgos = sorted(ctx.hallazgos, key=lambda h: h.severidad != S.CRITICO)
            severidades = {h.severidad for h in ctx.hallazgos}
            revision.estado = (
                "CRITICO" if S.CRITICO in severidades else "ADVERTENCIA" if S.ADVERTENCIA in severidades else "OK"
            )
        except Exception:
            revision.estado = "ERROR"
            raise
        finally:
            revision.terminada_at = datetime.now(UTC)
            await self._control.guardar_revision(revision)
        return revision

    async def _indices(self, ctx: _Contexto) -> None:
        faltan = await self._control.indices_faltantes()
        if faltan:
            ctx.agregar("INDICE_FALTANTE", S.CRITICO, "Faltan índices únicos en la base",
                        "Sin ellos la base acepta asientos o números duplicados.", len(faltan), ejemplos=faltan)

    async def _cadenas(self, ctx: _Contexto) -> None:
        grupos, contadores = await self._control.numeracion(ctx.tenant_id)
        for g in grupos:
            clave = (g["_id"]["d"], g["_id"]["g"])
            if contadores.get(clave, 0) < g["ultimo"]:
                ctx.agregar("SECUENCIA_ALTERADA", S.CRITICO, f"Numeración alterada en {clave[0]} {clave[1]}",
                            f"El contador va en {contadores.get(clave, 0)} y ya existe el asiento {g['ultimo']}.")
        # Las gestiones viejas no cambian: basta con la actual y la anterior.
        actual = gestion_de(datetime.now(UTC))
        for diario, gestion in sorted(contadores):
            if gestion < actual - 1:
                continue
            r = await self._posting.verificar_cadena(ctx.tenant_id, TipoDiario(diario), gestion)
            if not r["ok"]:
                donde = f" (asiento N° {r['numero']})" if r["numero"] else ""
                ctx.agregar("CADENA_ROTA", S.CRITICO, f"Libro alterado: diario {diario} {gestion}", f"{r['error']}{donde}")

    async def _mayor(self, ctx: _Contexto) -> None:
        async with self._uow_factory() as uow:  # una sola foto: las ventas en curso no generan diferencias falsas
            t = await self._control.totales_globales(ctx.tenant_id, session=uow.session)
        if t["mayor_debe"] != t["mayor_haber"]:
            ctx.agregar("MAYOR_DESCUADRADO", S.CRITICO, "El libro mayor no cuadra",
                        "La suma del debe es distinta de la del haber.", diferencia=t["mayor_debe"] - t["mayor_haber"])
        if t["mayor_debe"] != t["diario_debe"]:
            ctx.agregar("MAYOR_VS_DIARIO", S.CRITICO, "El mayor no coincide con el diario",
                        "Hay movimientos del mayor sin asiento, o asientos sin movimientos.",
                        diferencia=t["mayor_debe"] - t["diario_debe"])

    # ── Cada operación con su asiento ───────────────────────────────────────
    async def _documentos(self, ctx: _Contexto) -> None:
        if not ctx.inicio:
            return
        desde = max(ctx.inicio, datetime.now(UTC) - timedelta(days=ctx.dias))
        ingresos = {str(c.id) for c in ctx.cuentas if c.tipo == TipoCuenta.INGRESO}
        for doc in DOCUMENTOS:
            sospechosos: list[ObjectId] = []
            async for lote in self._control.documentos(doc.coleccion, ctx.tenant_id, doc.filtro, doc.campos, desde=desde):
                sospechosos += [i for i, _ in await self._comparar(ctx.tenant_id, doc, lote, ingresos)]
            if not sospechosos:
                continue
            # Segunda lectura: descarta lo que se registró o anuló justo durante la revisión.
            problemas: dict[str, list[tuple[ObjectId, str]]] = {}
            async for lote in self._control.documentos(doc.coleccion, ctx.tenant_id, doc.filtro, doc.campos, ids=sospechosos):
                for doc_id, tipo in await self._comparar(ctx.tenant_id, doc, lote, ingresos):
                    problemas.setdefault(tipo, []).append((doc_id, tipo))
            for tipo, casos in problemas.items():
                titulo, detalle = _TEXTOS[tipo]
                ctx.agregar(f"{doc.referencia}_{tipo}", S.CRITICO, titulo.format(doc.nombre.capitalize()), detalle,
                            len(casos), ejemplos=[_ref(i) for i, _ in casos])

    async def _comparar(self, tenant_id, doc: Documento, lote: list[dict], ingresos: set[str]) -> list[tuple[ObjectId, str]]:
        vigentes = await self._control.asientos_vigentes(tenant_id, doc.referencia, [str(d["_id"]) for d in lote])
        fallas = []
        for d in lote:
            asientos = vigentes.get(str(d["_id"]), [])
            monto = doc.monto(d).quantize(Decimal("0.01"))
            if doc.anulado(d):
                if asientos:
                    fallas.append((d["_id"], "ANULADA_CON_ASIENTO"))
            elif not asientos:
                if monto != CERO:  # sin importe no hay hecho contable
                    fallas.append((d["_id"], "SIN_ASIENTO"))
            elif len(asientos) > 1:
                fallas.append((d["_id"], "DUPLICADO"))
            else:
                a = asientos[0]
                registrado = (
                    sum((_d(ln.get("haber")) for ln in a["lineas"] if ln.get("cuenta_id") in ingresos), CERO)
                    if doc.referencia == "VENTA" else _d(a["total_debe"])
                )
                if abs(registrado - monto) > Decimal("0.01"):
                    fallas.append((d["_id"], "MONTO_DISTINTO"))
                elif doc.fecha and abs(_utc(d[doc.fecha]) - _utc(a["fecha"])) > timedelta(seconds=1):
                    fallas.append((d["_id"], "FECHA_DISTINTA"))
        return fallas

    # ── Módulos operativos contra el libro ──────────────────────────────────
    async def _auxiliares(self, ctx: _Contexto) -> None:
        c, t = self._control, ctx.tenant_id
        async with self._uow_factory() as uow:
            s = uow.session
            apertura = await self._asientos.vigentes_por_referencia(t, "APERTURA", session=s)
            pendientes = await c.cobros_pendientes(t, session=s)
            por_deuda = await c.deudas_por_cuenta(t, session=s)
            cuentas_credito = await c.cuentas_credito(t, session=s)
            id_de = {cta.codigo: str(cta.id) for cta in ctx.cuentas if cta.is_active}
            codigos_qr = set(pendientes) | ({ctx.roles[R.QR_POR_CONFIRMAR.value]} if R.QR_POR_CONFIRMAR.value in ctx.roles else set())
            saldo_qr = {
                cod: sum((await c.mayor_agrupado(t, [id_de[cod]], "cuenta_id", session=s)).values(), CERO)
                for cod in codigos_qr if cod in id_de
            }
            if apertura:
                deudas = await c.deudas_por_cliente(t, session=s)
                proveedores = await c.deudas_a_proveedores(t, session=s)
                inventario = await c.inventario_valorado(t, session=s)
                mayor_cxc = await c.mayor_agrupado(t, ctx.ids_rol(R.CXC_CLIENTES), "tercero_id", session=s)
                mayor_cxp = await c.mayor_agrupado(t, ctx.ids_rol(R.CXP_PROVEEDORES), "tercero_id", session=s)
                mayor_inv = await c.mayor_agrupado(t, ctx.ids_rol(R.INVENTARIO), "sucursal_id", session=s)

        for cod, saldo in saldo_qr.items():
            dif = saldo - pendientes.get(cod, CERO)
            if abs(dif) > TOLERANCIA:
                ctx.agregar("QR_VS_LIBRO", S.CRITICO, "Los cobros QR pendientes no coinciden con el libro",
                            f"La cuenta {cod} tiene Bs. {saldo:.2f} y los cobros por confirmar suman Bs. {pendientes.get(cod, CERO):.2f}. "
                            "Suele deberse a un asiento manual sobre esa cuenta.", diferencia=dif)

        malas = [
            (cc, _d(cc.get("saldo_total")) - por_deuda.get(str(cc["_id"]), CERO)) for cc in cuentas_credito
            if abs(_d(cc.get("saldo_total")) - por_deuda.get(str(cc["_id"]), CERO)) > TOLERANCIA
        ]
        if malas:
            ctx.agregar("CREDITO_INCONSISTENTE", S.CRITICO, "Créditos que no suman",
                        "El saldo del cliente es distinto de la suma de sus deudas pendientes.", len(malas),
                        sum((d for _, d in malas), CERO),
                        [f"{cc.get('cliente_nombre') or _ref(cc['_id'])}: Bs. {d:.2f}" for cc, d in malas])

        if not apertura:
            ctx.agregar("SIN_APERTURA", S.ADVERTENCIA, "Falta el asiento de apertura",
                        "Sin los saldos iniciales, el balance solo refleja lo ocurrido desde que empezó el libro y no se "
                        "pueden comparar clientes, proveedores ni inventario.")
            return
        nombres = {str(cc.get("cliente_id")): cc.get("cliente_nombre") for cc in cuentas_credito}
        self._diferencias(ctx, "CXC_VS_LIBRO", S.CRITICO, "Cuentas por cobrar distintas al libro",
                          deudas, mayor_cxc, TOLERANCIA, nombres)
        self._diferencias(ctx, "CXP_VS_LIBRO", S.CRITICO, "Cuentas por pagar distintas al libro",
                          proveedores, {k: -v for k, v in mayor_cxp.items()}, TOLERANCIA)
        # Advertencia: el costo del producto es "último costo", y un cambio de costo revaloriza el stock sin asiento.
        self._diferencias(ctx, "INVENTARIO_VS_LIBRO", S.ADVERTENCIA, "Inventario valorado distinto al libro",
                          inventario, mayor_inv, TOLERANCIA_INVENTARIO)

    @staticmethod
    def _diferencias(ctx, codigo, severidad, titulo, operativo: dict, libro: dict, tolerancia, nombres: dict | None = None):
        difs = {k: operativo.get(k, CERO) - libro.get(k, CERO) for k in set(operativo) | set(libro)}
        difs = {k: v for k, v in difs.items() if abs(v) > tolerancia}
        if not difs:
            return
        peores = sorted(difs.items(), key=lambda kv: -abs(kv[1]))
        ctx.agregar(codigo, severidad, titulo,
                    f"El módulo suma Bs. {sum(operativo.values(), CERO):.2f} y el libro Bs. {sum(libro.values(), CERO):.2f}.",
                    len(difs), sum(difs.values(), CERO),
                    [f"{(nombres or {}).get(str(k)) or (_ref(k) if k else 'sin identificar')}: Bs. {v:.2f}" for k, v in peores])

    async def _pendientes(self, ctx: _Contexto) -> None:
        c, t = self._control, ctx.tenant_id
        viejos = await c.cobros_pendientes_antes_de(t, datetime.now(UTC) - timedelta(days=DIAS_QR_VIEJO))
        if viejos:
            ctx.agregar("QR_SIN_CONFIRMAR", S.ADVERTENCIA, "Cobros QR sin confirmar",
                        f"Llevan más de {DIAS_QR_VIEJO} días sin que nadie los verifique en el banco.", viejos)
        negativos = await c.stock_negativo(t)
        if negativos:
            ctx.agregar("STOCK_NEGATIVO", S.ADVERTENCIA, "Productos con stock negativo",
                        "Se vendió más de lo registrado: falta una compra, un traslado o un conteo.", negativos)
        por_clasificar = -sum((await c.mayor_agrupado(t, ctx.ids_rol(R.INGRESOS_CAJA_POR_CLASIFICAR), "cuenta_id")).values(), CERO)
        if por_clasificar > TOLERANCIA:
            ctx.agregar("POR_CLASIFICAR", S.ADVERTENCIA, "Ingresos de caja por clasificar",
                        "Indica con un asiento manual si fueron aportes, préstamos u otros ingresos.", diferencia=por_clasificar)
        caja = await c.mayor_agrupado(t, ctx.ids_rol(R.CAJA_EFECTIVO), "sucursal_id")
        en_rojo = {k: v for k, v in caja.items() if v < -TOLERANCIA}
        if en_rojo:
            ctx.agregar("CAJA_NEGATIVA", S.ADVERTENCIA, "Caja con saldo negativo en el libro",
                        "Salió más efectivo del que entró: falta la apertura o un ingreso sin registrar.",
                        len(en_rojo), sum(en_rojo.values(), CERO))


_TEXTOS = {
    "SIN_ASIENTO": ("{} sin asiento", "La operación existe pero no está en los libros."),
    "ANULADA_CON_ASIENTO": ("{}: anuladas que siguen en los libros", "La operación se anuló y su asiento no se revirtió."),
    "DUPLICADO": ("{} registradas dos veces en los libros", "Hay más de un asiento vigente para la misma operación."),
    "MONTO_DISTINTO": ("{} con un monto distinto en los libros", "El documento se modificó después de contabilizarse."),
    "FECHA_DISTINTA": ("{} con otra fecha en los libros", "La fecha del documento cambió después de contabilizarse."),
}
