"""Casos de uso del contador sobre el libro diario: consultar, asiento manual, revertir, verificar."""
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.application.services.contabilidad.borrador import (
    AsientoBorrador,
    ContabilidadError,
    RecursoNoEncontrado,
    LineaBorrador,
)
from app.application.services.contabilidad.posting_service import PostingService
from app.domain.models.contabilidad import (
    AsientoContable,
    CuentaContable,
    NaturalezaCuenta,
    TipoDiario,
)
from app.domain.repositories.contabilidad_repository import (
    AsientoContableRepository,
    FiltroAsientos,
)
from app.domain.uow.base_uow import BaseUnitOfWork
from app.utils.errors import reintentar_transitorio


class LibroDiarioService:
    def __init__(
        self,
        asientos: AsientoContableRepository,
        posting: PostingService,
        uow_factory: Callable[[], BaseUnitOfWork],
    ):
        self._asientos = asientos
        self._posting = posting
        self._uow_factory = uow_factory

    async def listar(
        self, tenant_id: str, filtro: FiltroAsientos, page: int, limit: int
    ) -> tuple[list[AsientoContable], int]:
        return await self._asientos.listar(tenant_id, filtro, (page - 1) * limit, limit)

    async def obtener(self, tenant_id: str, asiento_id: str) -> AsientoContable:
        asiento = await self._asientos.por_id(tenant_id, asiento_id)
        if not asiento:
            raise RecursoNoEncontrado("Asiento no encontrado.")
        return asiento

    async def registrar_manual(
        self,
        tenant_id: str,
        fecha: datetime,
        descripcion: str,
        lineas: list[LineaBorrador],
        usuario_id: str,
        usuario_nombre: str,
        sucursal_id: str | None = None,
        diario: TipoDiario = TipoDiario.GENERAL,
        referencia_tipo: str = "MANUAL",
    ) -> AsientoContable:
        for ln in lineas:
            if ln.rol is not None:
                raise ContabilidadError("Los asientos manuales se registran por código de cuenta.")
            ln.sucursal_id = ln.sucursal_id or sucursal_id
        fecha_utc = fecha if fecha.tzinfo else fecha.replace(tzinfo=UTC)
        if fecha_utc > datetime.now(UTC) + timedelta(days=1):
            raise ContabilidadError("Un asiento manual no puede tener fecha futura.")
        borrador = AsientoBorrador(
            diario=diario,
            fecha=fecha,
            descripcion=descripcion,
            lineas=lineas,
            sucursal_id=sucursal_id,
            referencia_tipo=referencia_tipo,
            es_automatico=False,
        )

        async def _una_vez() -> AsientoContable:
            async with self._uow_factory() as uow:
                return await self._posting.publicar(
                    tenant_id, borrador, usuario_id, usuario_nombre, session=uow.session
                )

        return await reintentar_transitorio(_una_vez, "asiento_manual")

    async def revertir(
        self, tenant_id: str, asiento_id: str, motivo: str, usuario_id: str, usuario_nombre: str,
        fecha: datetime | None = None,
    ) -> AsientoContable:
        return await reintentar_transitorio(
            lambda: self._revertir_una_vez(tenant_id, asiento_id, motivo, usuario_id, usuario_nombre, fecha),
            "reversa_manual",
        )

    async def _revertir_una_vez(
        self, tenant_id: str, asiento_id: str, motivo: str, usuario_id: str, usuario_nombre: str,
        fecha: datetime | None,
    ) -> AsientoContable:
        async with self._uow_factory() as uow:
            asiento = await self._asientos.por_id(tenant_id, asiento_id, session=uow.session)
            if not asiento:
                raise RecursoNoEncontrado("Asiento no encontrado.")
            if asiento.es_automatico:
                # Los asientos automáticos se revierten anulando su documento de origen
                # (venta, abono…), para que operación y contabilidad no diverjan.
                raise ContabilidadError(
                    f"El asiento {asiento.codigo or asiento.numero} es automático ({asiento.referencia_tipo}). "
                    "Anula el documento de origen para revertirlo."
                )
            return await self._posting.revertir(
                tenant_id, asiento, motivo, usuario_id, usuario_nombre, fecha=fecha, session=uow.session
            )

    async def saldos(
        self, tenant_id: str, cuentas: list[CuentaContable], hasta: datetime | None = None,
        sucursal_id: str | None = None,
    ) -> list[dict]:
        """Saldo de cada cuenta según su naturaleza; las de grupo suman a sus descendientes."""
        movs = await self._asientos.saldos_por_cuenta(tenant_id, hasta, sucursal_id)
        por_codigo: dict[str, tuple[Decimal, Decimal]] = {}
        codigo_de = {str(c.id): c.codigo for c in cuentas}
        for cuenta_id, (debe, haber) in movs.items():
            codigo = codigo_de.get(cuenta_id)
            if codigo:
                d, h = por_codigo.get(codigo, (Decimal("0"), Decimal("0")))
                por_codigo[codigo] = (d + debe, h + haber)

        filas = []
        for c in cuentas:
            debe = sum((d for cod, (d, _) in por_codigo.items() if cod == c.codigo or cod.startswith(c.codigo + ".")), Decimal("0"))
            haber = sum((h for cod, (_, h) in por_codigo.items() if cod == c.codigo or cod.startswith(c.codigo + ".")), Decimal("0"))
            saldo = debe - haber if c.naturaleza == NaturalezaCuenta.DEUDORA else haber - debe
            filas.append({"cuenta_id": str(c.id), "codigo": c.codigo, "debe": debe, "haber": haber, "saldo": saldo})
        return filas

    async def verificar_integridad(self, tenant_id: str, gestion: int) -> list[dict]:
        resultados = []
        for diario in TipoDiario:
            r = await self._posting.verificar_cadena(tenant_id, diario, gestion)
            if r["asientos"] or not r["ok"]:
                resultados.append({"diario": diario.value, **r})
        return resultados
