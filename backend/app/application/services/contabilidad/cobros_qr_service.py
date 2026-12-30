"""Confirmación manual de cobros por QR y transferencia.

Mientras no haya integración con los bancos, una persona compara el cobro con el
extracto y lo confirma. Hasta entonces el dinero está en "por confirmar", no en Bancos.
"""
from datetime import UTC, datetime
from decimal import Decimal

from bson import ObjectId
from fastapi import HTTPException

from app.application.services.contabilidad.borrador import (
    ContabilidadError,
    RecursoNoEncontrado,
    redondear,
)
from app.application.services.contabilidad.fabrica import (
    posting_service,
    repositorio_asientos,
)
from app.application.services.contabilidad.integracion import publicar_confirmacion_qr
from app.domain.models.base import DecimalMoney
from app.domain.models.contabilidad import AsientoContable, CobroQR, EstadoCobroQR
from app.domain.models.sale import QRInfo, Sale
from app.domain.models.user import User, UserRole
from app.infrastructure.uow.mongo_uow import MongoUnitOfWork
from app.utils.errors import reintentar_transitorio

_ROLES_MATRIZ = {UserRole.SUPERADMIN, UserRole.ADMIN_MATRIZ}


def _nombre(user: User) -> str:
    return user.full_name or user.username


def _validar_datos(banco: str, referencia: str, monto) -> tuple[str, str, Decimal]:
    banco, referencia, monto = banco.strip(), referencia.strip(), redondear(monto)
    if not banco or not referencia:
        raise ContabilidadError("Indica el banco y el número de referencia.")
    if monto <= 0:
        raise ContabilidadError("El monto recibido debe ser mayor a 0.")
    return banco, referencia, monto


class CobrosQRService:
    @staticmethod
    async def listar(tenant_id: str, estado: EstadoCobroQR, sucursal_id: str | None, page: int, limit: int):
        return await repositorio_asientos().listar_cobros_qr(tenant_id, estado, sucursal_id, (page - 1) * limit, limit)

    # ── Confirmar ───────────────────────────────────────────────────────────
    @staticmethod
    async def confirmar(
        tenant_id: str, asiento_id: str, banco: str, referencia: str, monto, user: User
    ) -> AsientoContable:
        """Confirma cualquier cobro pendiente (venta, abono, ingreso de caja, copago)."""
        banco, referencia, monto = _validar_datos(banco, referencia, monto)

        async def _una_vez() -> AsientoContable:
            async with MongoUnitOfWork() as uow:
                origen = await repositorio_asientos().por_id(tenant_id, asiento_id, session=uow.session)
                if not origen or not origen.cobro_qr:
                    raise RecursoNoEncontrado("Cobro no encontrado.")
                asiento = await CobrosQRService._confirmar_asiento(origen, banco, referencia, monto, user, uow.session)
                if origen.referencia_tipo == "VENTA" and origen.referencia_id:
                    sale = await Sale.find_one({"_id": _oid(origen.referencia_id), "tenant_id": tenant_id}, session=uow.session)
                    if sale:
                        await CobrosQRService._marcar_venta(sale, banco, referencia, monto, user, uow.session)
                return asiento

        return await reintentar_transitorio(_una_vez, "confirmar_qr")

    @staticmethod
    async def confirmar_venta(tenant_id: str, sale_id: str, banco: str, referencia: str, monto, user: User) -> Sale:
        """Confirmación desde Control QR (la usa también la sucursal)."""
        try:
            banco, referencia, monto = _validar_datos(banco, referencia, monto)
            return await reintentar_transitorio(
                lambda: CobrosQRService._confirmar_venta_una_vez(tenant_id, sale_id, banco, referencia, monto, user),
                "confirmar_qr_venta",
            )
        except ContabilidadError as e:
            raise HTTPException(status_code=422, detail=str(e)) from e

    @staticmethod
    async def _confirmar_venta_una_vez(tenant_id, sale_id, banco, referencia, monto, user) -> Sale:
        async with MongoUnitOfWork() as uow:
            sale = await Sale.find_one({"_id": _oid(sale_id), "tenant_id": tenant_id}, session=uow.session)
            if not sale:
                raise HTTPException(status_code=404, detail="Venta no encontrada.")
            if user.role not in _ROLES_MATRIZ and sale.sucursal_id != (user.sucursal_id or "CENTRAL"):
                raise HTTPException(status_code=403, detail="Solo puedes confirmar pagos QR de tu propia sucursal")
            if sale.anulada:
                raise HTTPException(status_code=400, detail="La venta está anulada: no hay cobro que confirmar.")

            vigentes = await repositorio_asientos().vigentes_por_referencia(
                tenant_id, "VENTA", str(sale.id), session=uow.session
            )
            origen = vigentes[0] if vigentes else None
            # Una venta anterior al libro no tiene asiento: solo se marca como confirmada.
            if origen and origen.cobro_qr:
                if origen.cobro_qr.estado == EstadoCobroQR.PENDIENTE:
                    await CobrosQRService._confirmar_asiento(origen, banco, referencia, monto, user, uow.session)
                else:
                    await CobrosQRService._corregir_datos(origen, banco, referencia, monto, uow.session)
            await CobrosQRService._marcar_venta(sale, banco, referencia, monto, user, uow.session)
            return sale

    @staticmethod
    async def _confirmar_asiento(origen, banco, referencia, monto, user, session) -> AsientoContable:
        cobro = origen.cobro_qr
        if cobro.estado != EstadoCobroQR.PENDIENTE:
            raise ContabilidadError("Este cobro ya fue confirmado o anulado.")
        if monto != redondear(cobro.monto) and user.role not in _ROLES_MATRIZ:
            # Aceptar otro monto lleva la diferencia a faltantes/sobrantes: no lo decide la caja.
            raise ContabilidadError(
                f"El cobro es de Bs. {cobro.monto} y el monto recibido es Bs. {monto}. "
                "Solo un administrador de la empresa puede confirmar un monto distinto."
            )
        return await publicar_confirmacion_qr(origen.tenant_id, origen, monto, banco, referencia, user, session)

    @staticmethod
    async def _corregir_datos(origen, banco, referencia, monto, session) -> None:
        """Ya confirmado: se puede corregir el banco o la referencia, no el dinero."""
        cobro = origen.cobro_qr
        if monto != redondear(cobro.monto_recibido or cobro.monto):
            raise ContabilidadError(
                "El monto ya está registrado en Bancos. Para cambiarlo, un administrador debe anular la confirmación."
            )
        await repositorio_asientos().actualizar_cobro_qr(
            origen.tenant_id, str(origen.id), cobro.model_copy(update={"banco": banco, "referencia": referencia}),
            estado_actual=cobro.estado, session=session,
        )

    @staticmethod
    async def _marcar_venta(sale: Sale, banco, referencia, monto, user, session) -> None:
        info = sale.qr_info or QRInfo()
        info.banco, info.referencia, info.monto_transferido = banco, referencia, DecimalMoney(str(monto))
        if not info.confirmado:
            info.confirmado, info.confirmado_at, info.confirmado_por = True, datetime.now(UTC), _nombre(user)
        sale.qr_info = info
        await sale.save(session=session)

    # ── Deshacer una confirmación ───────────────────────────────────────────
    @staticmethod
    async def anular_confirmacion(tenant_id: str, asiento_id: str, motivo: str, user: User) -> AsientoContable:
        """El cobro vuelve a pendiente con un contraasiento (se confirmó por error)."""

        async def _una_vez() -> AsientoContable:
            async with MongoUnitOfWork() as uow:
                repo = repositorio_asientos()
                origen = await repo.por_id(tenant_id, asiento_id, session=uow.session)
                if not origen or not origen.cobro_qr:
                    raise RecursoNoEncontrado("Cobro no encontrado.")
                cobro = origen.cobro_qr
                if cobro.estado != EstadoCobroQR.CONFIRMADO or not cobro.asiento_confirmacion_id:
                    raise ContabilidadError("Este cobro no está confirmado.")
                confirmacion = await repo.por_id(tenant_id, cobro.asiento_confirmacion_id, session=uow.session)
                if not confirmacion:
                    raise RecursoNoEncontrado("No se encontró el asiento de confirmación.")
                reversa = await posting_service().revertir(
                    tenant_id, confirmacion, motivo, str(user.id), _nombre(user), session=uow.session
                )
                pendiente = CobroQR(monto=cobro.monto, cuenta_codigo=cobro.cuenta_codigo)
                if not await repo.actualizar_cobro_qr(
                    tenant_id, asiento_id, pendiente, estado_actual=EstadoCobroQR.CONFIRMADO, session=uow.session
                ):
                    raise ContabilidadError("Este cobro no está confirmado.")
                if origen.referencia_tipo == "VENTA" and origen.referencia_id:
                    sale = await Sale.find_one({"_id": _oid(origen.referencia_id), "tenant_id": tenant_id}, session=uow.session)
                    if sale:
                        sale.qr_info = QRInfo()
                        await sale.save(session=uow.session)
                return reversa

        return await reintentar_transitorio(_una_vez, "anular_confirmacion_qr")


def _oid(valor: str):
    return ObjectId(valor) if ObjectId.is_valid(valor) else None
