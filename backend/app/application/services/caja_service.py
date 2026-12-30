from app.infrastructure.db import get_client
import logging
from app.utils.errors import reintentar_transitorio
from app.utils.errors import CajaErrors, handle_service_error
from datetime import datetime, timezone
from decimal import Decimal
from bson import ObjectId
from fastapi import HTTPException

from app.domain.models.caja import CajaSesion, CajaMovimiento, EstadoSesion, SubtipoMovimiento
from app.domain.models.user import User
from app.domain.schemas.caja import AbrirCajaIn, CerrarCajaIn
from app.domain.models.base import DecimalMoney
from app.application.services.caja_access import puede_acceder_sesion
from app.application.services.caja_totales import calcular_totales

logger = logging.getLogger("CajaService")

class CajaService:
    @staticmethod
    async def get_sesion_autorizada(sesion_id: str, current_user: User) -> CajaSesion:
        """Carga una sesión verificando tenant, sucursal y dueño. 404 si no existe,
        el id es inválido o el usuario no tiene acceso (no se revela su existencia)."""
        if not ObjectId.is_valid(sesion_id):
            raise HTTPException(status_code=404, detail=CajaErrors.SESION_NO_ENCONTRADA)
        sesion = await CajaSesion.find_one(
            CajaSesion.id == ObjectId(sesion_id),
            CajaSesion.tenant_id == (current_user.tenant_id or "default"),
        )
        if not sesion or not puede_acceder_sesion(current_user, sesion):
            raise HTTPException(status_code=404, detail=CajaErrors.SESION_NO_ENCONTRADA)
        return sesion

    @staticmethod
    async def abrir_caja(body: AbrirCajaIn, current_user: User, ip: str = None, user_agent: str = None) -> CajaSesion:
        tenant_id   = current_user.tenant_id or "default"
        sucursal_id = current_user.sucursal_id or body.sucursal_id or "CENTRAL"

        sesion_existente = await CajaSesion.find_one(
            CajaSesion.tenant_id   == tenant_id,
            CajaSesion.sucursal_id == sucursal_id,
            CajaSesion.cajero_id   == str(current_user.id),
            CajaSesion.estado      == EstadoSesion.ABIERTA,
        )
        if sesion_existente:
            raise HTTPException(status_code=400, detail=CajaErrors.SESION_YA_ABIERTA)

        client = get_client()
        try:
            async with await client.start_session() as session:
                async with session.start_transaction():
                    monto = DecimalMoney(str(round(body.monto_inicial, 1)))
                    sesion = CajaSesion(
                        tenant_id    = tenant_id,
                        sucursal_id  = sucursal_id,
                        cajero_id    = str(current_user.id),
                        cajero_name  = current_user.full_name or current_user.username,
                        monto_inicial= monto,
                        estado       = EstadoSesion.ABIERTA,
                        ip_apertura  = ip,
                        user_agent_apertura = user_agent,
                    )
                    await sesion.create(session=session)

                    await CajaMovimiento(
                        tenant_id   = tenant_id,
                        sucursal_id = sucursal_id,
                        sesion_id   = str(sesion.id),
                        cajero_id   = str(current_user.id),
                        cajero_name = current_user.full_name or current_user.username,
                        subtipo     = SubtipoMovimiento.APERTURA,
                        tipo        = "INGRESO",
                        monto       = monto,
                        descripcion = "Apertura de caja",
                    ).create(session=session)

                    return sesion
        except HTTPException:
            raise
        except Exception as e:
            raise handle_service_error(e, "al abrir la caja")

    @staticmethod
    async def cerrar_caja(sesion_id: str, body: CerrarCajaIn, current_user: User) -> CajaSesion:
        sesion = await CajaService.get_sesion_autorizada(sesion_id, current_user)
        if sesion.estado == EstadoSesion.CERRADA:
            raise HTTPException(status_code=400, detail=CajaErrors.SESION_YA_CERRADA)

        return await reintentar_transitorio(
            lambda: CajaService._cerrar_una_vez(sesion_id, body, current_user), "cerrar_caja"
        )

    @staticmethod
    async def _cerrar_una_vez(sesion_id: str, body: CerrarCajaIn, current_user: User) -> CajaSesion:
        """Cierra, calcula la diferencia del arqueo y la contabiliza en una sola transacción."""
        from app.application.services.contabilidad.integracion import ContabilidadIntegracion

        async with await get_client().start_session() as session:
            async with session.start_transaction():
                sesion = await CajaSesion.get(sesion_id, session=session)
                if not sesion or sesion.estado == EstadoSesion.CERRADA:
                    raise HTTPException(status_code=400, detail=CajaErrors.SESION_YA_CERRADA)
                movimientos = await CajaMovimiento.find(
                    {"tenant_id": sesion.tenant_id, "sesion_id": sesion_id}, session=session
                ).to_list()
                esperado = calcular_totales(movimientos, sesion.monto_inicial).saldo_calculado
                contado = Decimal(str(round(body.monto_fisico_contado, 1)))

                sesion.estado = EstadoSesion.CERRADA
                sesion.cerrada_at = datetime.now(timezone.utc)
                sesion.monto_cierre_fisico = DecimalMoney(str(contado))
                sesion.monto_diferencia = DecimalMoney(str((contado - esperado).quantize(Decimal("0.01"))))
                sesion.notas_cierre = body.notas
                await sesion.save(session=session)
                await ContabilidadIntegracion.registrar_arqueo(sesion, sesion.monto_diferencia, current_user, session)
                return sesion

    @staticmethod
    async def registrar_movimiento_manual(
        sesion: CajaSesion,
        current_user: User,
        tipo: str,
        subtipo: SubtipoMovimiento,
        monto,
        descripcion: str | None,
        metodo: str = "EFECTIVO",
        categoria_id: str | None = None,
    ) -> CajaMovimiento:
        """Gasto o ingreso manual del cajero + su asiento, en una sola transacción."""
        monto_dec = DecimalMoney(str(monto))
        if monto_dec <= 0:
            raise HTTPException(status_code=400, detail="El monto debe ser mayor a 0.")
        return await reintentar_transitorio(
            lambda: CajaService._movimiento_manual_una_vez(
                sesion, current_user, tipo, subtipo, monto_dec, descripcion, metodo, categoria_id
            ),
            "movimiento_caja",
        )

    @staticmethod
    async def _movimiento_manual_una_vez(
        sesion: CajaSesion,
        current_user: User,
        tipo: str,
        subtipo: SubtipoMovimiento,
        monto_dec,
        descripcion: str | None,
        metodo: str,
        categoria_id: str | None,
    ) -> CajaMovimiento:

        from app.application.services.contabilidad.integracion import ContabilidadIntegracion

        client = get_client()
        async with await client.start_session() as session:
            async with session.start_transaction():
                mov = CajaMovimiento(
                    tenant_id   = sesion.tenant_id,
                    sucursal_id = sesion.sucursal_id,
                    sesion_id   = str(sesion.id),
                    cajero_id   = str(current_user.id),
                    cajero_name = current_user.full_name or current_user.username,
                    subtipo     = subtipo,
                    tipo        = tipo,
                    monto       = monto_dec,
                    descripcion = descripcion or "Sin descripción",
                    categoria_id= categoria_id,
                )
                await mov.create(session=session)
                await ContabilidadIntegracion.registrar_movimiento_caja(mov, current_user, session, metodo)
                return mov
