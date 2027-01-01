"""Fachada que usan los módulos operativos (ventas, caja, créditos, compras).

Cada método corre en la `session` de la operación: si el asiento no se puede
publicar, se lanza HTTPException(422) y la transacción completa se aborta
(modo estricto, decisión del 2026-12-18). Nunca se traga un error.
"""
import logging

from fastapi import HTTPException

from app.application.services.contabilidad import reglas
from app.application.services.contabilidad.borrador import (
    AsientoBorrador,
    ContabilidadError,
)
from app.application.services.contabilidad.fabrica import (
    posting_service,
    repositorio_asientos,
)
from app.domain.models.contabilidad import AsientoContable

logger = logging.getLogger("ContabilidadIntegracion")


def _usuario(user) -> tuple[str | None, str | None]:
    if user is None:
        return None, "SISTEMA"
    return str(user.id), (getattr(user, "full_name", None) or getattr(user, "username", None))


async def _publicar(tenant_id: str, borrador: AsientoBorrador, user, session) -> AsientoContable | None:
    if not borrador.lineas:
        return None  # operación sin importe (p.ej. venta en cero): no hay hecho contable
    uid, nombre = _usuario(user)
    try:
        return await posting_service().publicar(tenant_id, borrador, uid, nombre, session=session)
    except ContabilidadError as e:
        logger.warning("Asiento rechazado (%s %s): %s", borrador.referencia_tipo, borrador.referencia_id, e)
        raise HTTPException(status_code=422, detail=f"Contabilidad: {e}") from e


async def _revertir_por_clave(tenant_id: str, clave: str, motivo: str, user, session) -> AsientoContable | None:
    original = await repositorio_asientos().por_clave(tenant_id, clave, session=session)
    if not original:
        # Operación anterior a la Fase 1 (sin asiento): no hay nada que revertir.
        logger.info("Sin asiento para %s; reversa omitida.", clave)
        return None
    uid, nombre = _usuario(user)
    try:
        return await posting_service().revertir(tenant_id, original, motivo, uid, nombre, session=session)
    except ContabilidadError as e:
        raise HTTPException(status_code=422, detail=f"Contabilidad: {e}") from e


class ContabilidadIntegracion:
    @staticmethod
    async def registrar_venta(sale, user, session) -> AsientoContable | None:
        return await _publicar(sale.tenant_id, reglas.asiento_venta(sale), user, session)

    @staticmethod
    async def revertir_venta(sale, motivo: str, user, session) -> AsientoContable | None:
        return await _revertir_por_clave(sale.tenant_id, f"VENTA:{sale.id}", f"Anulación de venta ({motivo})", user, session)

    @staticmethod
    async def registrar_movimiento_caja(mov, user, session, metodo: str = "EFECTIVO") -> AsientoContable | None:
        return await _publicar(mov.tenant_id, reglas.asiento_movimiento_caja(mov, metodo), user, session)

    @staticmethod
    async def registrar_abono(transaccion, cliente_id: str | None, user, session) -> AsientoContable | None:
        return await _publicar(transaccion.tenant_id, reglas.asiento_abono_cliente(transaccion, cliente_id), user, session)

    @staticmethod
    async def revertir_abono(transaccion, motivo: str, user, session) -> AsientoContable | None:
        return await _revertir_por_clave(transaccion.tenant_id, f"ABONO:{transaccion.id}", f"Anulación de abono ({motivo})", user, session)

    @staticmethod
    async def registrar_recepcion_compra(reception, user, session) -> AsientoContable | None:
        return await _publicar(reception.tenant_id, reglas.asiento_recepcion_compra(reception), user, session)
