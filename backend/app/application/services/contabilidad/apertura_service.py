"""Saldos iniciales: apertura del libro, y movimientos de fondos entre caja y banco."""
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal

from app.application.services.contabilidad.borrador import (
    CERO,
    AsientoBorrador,
    ContabilidadError,
    LineaBorrador,
    redondear,
)
from app.application.services.contabilidad.libro_diario_service import (
    LibroDiarioService,
)
from app.application.services.contabilidad.plan_cuentas_service import (
    PlanCuentasService,
)
from app.application.services.contabilidad.posting_service import PostingService
from app.domain.models.contabilidad import AsientoContable, RolContable as R, TipoDiario
from app.domain.repositories.contabilidad_repository import (
    AsientoContableRepository,
    CuentaContableRepository,
)
from app.domain.uow.base_uow import BaseUnitOfWork
from app.utils.errors import reintentar_transitorio

ACTIVOS_FIJOS = "1.2.1"
PRESTAMOS = "2.2.1"


@dataclass
class SaldosContados:
    """Lo que el sistema no puede saber y una persona cuenta o consulta."""

    caja: dict[str, Decimal] = field(default_factory=dict)  # efectivo por sucursal
    bancos: Decimal = CERO
    tarjetas: Decimal = CERO
    activos_fijos: Decimal = CERO
    prestamos: Decimal = CERO


class AperturaService:
    def __init__(
        self,
        cuentas: CuentaContableRepository,
        asientos: AsientoContableRepository,
        plan: PlanCuentasService,
        posting: PostingService,
        control,
        uow_factory: Callable[[], BaseUnitOfWork],
    ):
        self._cuentas = cuentas
        self._asientos = asientos
        self._plan = plan
        self._posting = posting
        self._control = control
        self._uow_factory = uow_factory

    async def estado(self, tenant_id: str) -> dict:
        """Lo que el sistema ya conoce, para mostrarlo antes de registrar."""
        vigentes = await self._asientos.vigentes_por_referencia(tenant_id, "APERTURA")
        inventario = await self._control.inventario_valorado(tenant_id)
        return {
            "registrada": bool(vigentes),
            "asiento_id": str(vigentes[0].id) if vigentes else None,
            "asiento_codigo": vigentes[0].codigo if vigentes else None,
            "fecha": vigentes[0].fecha if vigentes else None,
            "inventario": sum(inventario.values(), CERO),
            "clientes": sum((await self._control.deudas_por_cliente(tenant_id)).values(), CERO),
            "proveedores": sum((await self._control.deudas_a_proveedores(tenant_id)).values(), CERO),
        }

    async def registrar(self, tenant_id: str, saldos: SaldosContados, usuario_id: str, usuario_nombre: str) -> AsientoContable:
        for monto in (*saldos.caja.values(), saldos.bancos, saldos.tarjetas, saldos.activos_fijos, saldos.prestamos):
            if monto < 0:
                raise ContabilidadError("Los saldos iniciales no pueden ser negativos.")
        return await reintentar_transitorio(
            lambda: self._registrar_una_vez(tenant_id, saldos, usuario_id, usuario_nombre), "apertura_contable"
        )

    async def _registrar_una_vez(self, tenant_id, saldos: SaldosContados, usuario_id, usuario_nombre) -> AsientoContable:
        async with self._uow_factory() as uow:
            s = uow.session
            if await self._asientos.vigentes_por_referencia(tenant_id, "APERTURA", session=s):
                raise ContabilidadError("La apertura ya está registrada. Para rehacerla, revierte primero ese asiento.")
            config = await self._plan.asegurar_plan(tenant_id, session=s)
            n = await self._asientos.contar_por_referencia(tenant_id, "APERTURA", session=s)
            ids = {c.codigo: str(c.id) for c in await self._cuentas.listar(tenant_id, session=s)}
            borrador = AsientoBorrador(
                diario=TipoDiario.GENERAL, fecha=datetime.now(UTC), descripcion="Asiento de apertura: saldos iniciales",
                referencia_tipo="APERTURA", referencia_id="APERTURA", clave_idempotencia=f"APERTURA:{n + 1}",
                es_automatico=False,
            )

            async def llevar_a(codigo: str, objetivo: dict, campo: str, glosa: str, *, pasivo=False, solo=None):
                """Agrega lo que falta para que la cuenta quede en `objetivo`.

                Se resta lo que el libro ya tiene, porque pudo haber ventas antes de la apertura.
                """
                if codigo not in ids:
                    raise ContabilidadError(f"La cuenta {codigo} no existe o está inactiva.")
                libro = await self._control.mayor_agrupado(tenant_id, [ids[codigo]], campo, session=s)
                for clave in solo if solo is not None else sorted(set(objetivo) | set(libro), key=str):
                    destino = objetivo.get(clave, CERO)
                    falta = redondear((-destino if pasivo else destino) - libro.get(clave, CERO))
                    if falta == CERO:
                        continue
                    borrador.lineas.append(LineaBorrador(
                        debe=max(falta, CERO), haber=max(-falta, CERO), cuenta_codigo=codigo, descripcion=glosa,
                        sucursal_id=clave if campo == "sucursal_id" else None,
                        tercero_id=clave if campo == "tercero_id" else None,
                        tercero_tipo=("PROVEEDOR" if pasivo else "CLIENTE") if campo == "tercero_id" and clave else None,
                    ))

            async def total(codigo: str, monto: Decimal, glosa: str, *, pasivo=False):
                if monto > 0:
                    clave = ids.get(codigo, "")
                    await llevar_a(codigo, {clave: monto}, "cuenta_id", glosa, pasivo=pasivo)

            rol = config.cuentas_por_rol
            c = self._control
            await llevar_a(rol[R.CAJA_EFECTIVO.value], saldos.caja, "sucursal_id", "Efectivo contado", solo=list(saldos.caja))
            await total(rol[R.BANCO_QR.value], saldos.bancos, "Saldo en bancos")
            await total(rol[R.TARJETAS_POR_COBRAR.value], saldos.tarjetas, "Tarjetas por acreditar")
            await llevar_a(rol[R.INVENTARIO.value], await c.inventario_valorado(tenant_id, session=s), "sucursal_id", "Inventario al costo")
            await llevar_a(rol[R.CXC_CLIENTES.value], await c.deudas_por_cliente(tenant_id, session=s), "tercero_id", "Deuda de cliente")
            await total(ACTIVOS_FIJOS, saldos.activos_fijos, "Muebles, equipos y otros activos fijos")
            await llevar_a(
                rol[R.CXP_PROVEEDORES.value], await c.deudas_a_proveedores(tenant_id, session=s), "tercero_id",
                "Deuda con proveedor", pasivo=True,
            )
            await total(PRESTAMOS, saldos.prestamos, "Préstamos por pagar", pasivo=True)

            # El patrimonio inicial es lo que se tiene menos lo que se debe.
            patrimonio = borrador.total_debe - borrador.total_haber
            if not borrador.lineas:
                raise ContabilidadError("No hay saldos iniciales que registrar.")
            borrador.lineas.append(LineaBorrador(
                haber=max(patrimonio, CERO), debe=max(-patrimonio, CERO), cuenta_codigo=rol[R.CAPITAL.value],
                descripcion="Patrimonio inicial",
            ))
            if patrimonio == CERO:
                borrador.lineas.pop()
            return await self._posting.publicar(tenant_id, borrador, usuario_id, usuario_nombre, session=s)


# ── Movimientos de fondos ───────────────────────────────────────────────────

class FondosService:
    """Traslados de dinero propio, sin que el usuario tenga que saber debe y haber."""

    def __init__(self, plan: PlanCuentasService, diario: LibroDiarioService):
        self._plan = plan
        self._diario = diario

    async def registrar(
        self, tenant_id: str, tipo: str, monto, fecha: datetime, referencia: str, sucursal_id: str | None,
        comision, usuario_id: str, usuario_nombre: str,
    ) -> AsientoContable:
        monto, comision = redondear(monto), redondear(comision or 0)
        if monto <= 0:
            raise ContabilidadError("El monto debe ser mayor a 0.")
        if comision < 0 or comision >= monto:
            raise ContabilidadError("La comisión debe ser menor que el monto.")
        if comision and tipo != "ACREDITACION_TARJETA":
            raise ContabilidadError("Solo la acreditación de tarjetas lleva comisión.")
        rol = (await self._plan.obtener_config(tenant_id)).cuentas_por_rol
        caja, banco = rol[R.CAJA_EFECTIVO.value], rol[R.BANCO_QR.value]
        origen, destino, glosa = {
            "DEPOSITO": (caja, banco, "Depósito de efectivo al banco"),
            "RETIRO": (banco, caja, "Retiro de efectivo del banco"),
            "ACREDITACION_TARJETA": (rol[R.TARJETAS_POR_COBRAR.value], banco, "Acreditación de cobros con tarjeta"),
        }[tipo]
        lineas = [LineaBorrador(debe=monto - comision, cuenta_codigo=destino, descripcion=glosa)]
        if comision:
            lineas.append(LineaBorrador(
                debe=comision, cuenta_codigo=rol[R.COMISIONES_FINANCIERAS.value], descripcion="Comisión de la tarjeta"
            ))
        lineas.append(LineaBorrador(haber=monto, cuenta_codigo=origen, descripcion=glosa))
        return await self._diario.registrar_manual(
            tenant_id, fecha, f"{glosa} — {referencia.strip()}", lineas, usuario_id, usuario_nombre, sucursal_id,
            TipoDiario.BANCO, referencia_tipo="FONDOS",
        )
