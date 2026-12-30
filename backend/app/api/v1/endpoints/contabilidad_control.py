"""Control contable: cobros QR por confirmar, integridad, apertura, fondos y auxiliares."""
import math
from typing import Literal

from fastapi import APIRouter, Depends, Query

from app.api.v1.endpoints.contabilidad import _error, _nombre, require_contabilidad
from app.application.services.contabilidad.apertura_service import SaldosContados
from app.application.services.contabilidad.borrador import (
    ContabilidadError,
    RecursoNoEncontrado,
)
from app.application.services.contabilidad.cobros_qr_service import CobrosQRService
from app.application.services.contabilidad.fabrica import (
    apertura_service,
    auxiliares_service,
    fondos_service,
    monitor_contable_service,
)
from app.domain.models.contabilidad import EstadoCobroQR
from app.domain.models.user import User
from app.domain.schemas.contabilidad import AsientoOut
from app.domain.schemas.contabilidad_control import (
    AperturaEstadoOut,
    AperturaIn,
    AuxiliarOut,
    CobroQROut,
    CobrosQRPaginaOut,
    ConfirmarCobroIn,
    FondosIn,
    MotivoIn,
    RevisionOut,
)

router = APIRouter()


# ── Cobros QR y transferencias ───────────────────────────────────────────────

@router.get("/cobros-qr", response_model=CobrosQRPaginaOut)
async def listar_cobros_qr(
    estado: EstadoCobroQR = EstadoCobroQR.PENDIENTE,
    sucursal_id: str | None = None,
    page: int = Query(1, ge=1),
    limit: int = Query(25, ge=1, le=100),
    current_user: User = Depends(require_contabilidad),
):
    items, total, monto = await CobrosQRService.listar(current_user.tenant_id, estado, sucursal_id, page, limit)
    return CobrosQRPaginaOut(
        items=[CobroQROut.de(a) for a in items], total=total, monto_total=float(monto), page=page,
        pages=max(1, math.ceil(total / limit)),
    )


@router.post("/cobros-qr/{asiento_id}/confirmar", response_model=AsientoOut, status_code=201)
async def confirmar_cobro_qr(asiento_id: str, data: ConfirmarCobroIn, current_user: User = Depends(require_contabilidad)):
    try:
        return AsientoOut.de(await CobrosQRService.confirmar(
            current_user.tenant_id, asiento_id, data.banco, data.referencia, data.monto_recibido, current_user
        ))
    except (ContabilidadError, RecursoNoEncontrado) as e:
        raise _error(e) from e


@router.post("/cobros-qr/{asiento_id}/anular-confirmacion", response_model=AsientoOut, status_code=201)
async def anular_confirmacion_qr(asiento_id: str, data: MotivoIn, current_user: User = Depends(require_contabilidad)):
    try:
        return AsientoOut.de(await CobrosQRService.anular_confirmacion(
            current_user.tenant_id, asiento_id, data.motivo, current_user
        ))
    except (ContabilidadError, RecursoNoEncontrado) as e:
        raise _error(e) from e


# ── Revisión de integridad ───────────────────────────────────────────────────

@router.get("/revisiones", response_model=list[RevisionOut])
async def listar_revisiones(current_user: User = Depends(require_contabilidad)):
    return [RevisionOut.de(r) for r in await monitor_contable_service().historial(current_user.tenant_id)]


@router.post("/revisiones", response_model=RevisionOut, status_code=201)
async def revisar_ahora(dias: int = Query(35, ge=1, le=400), current_user: User = Depends(require_contabilidad)):
    """Solo lee operaciones y libros; guarda el resultado de la revisión."""
    return RevisionOut.de(await monitor_contable_service().revisar(current_user.tenant_id, _nombre(current_user), dias))


# ── Apertura y fondos ────────────────────────────────────────────────────────

@router.get("/apertura", response_model=AperturaEstadoOut)
async def estado_apertura(current_user: User = Depends(require_contabilidad)):
    return await apertura_service().estado(current_user.tenant_id)


@router.post("/apertura", response_model=AsientoOut, status_code=201)
async def registrar_apertura(data: AperturaIn, current_user: User = Depends(require_contabilidad)):
    saldos = SaldosContados(
        caja={c.sucursal_id: c.monto for c in data.caja}, bancos=data.bancos, tarjetas=data.tarjetas,
        activos_fijos=data.activos_fijos, prestamos=data.prestamos,
    )
    try:
        return AsientoOut.de(await apertura_service().registrar(
            current_user.tenant_id, saldos, str(current_user.id), _nombre(current_user)
        ))
    except (ContabilidadError, RecursoNoEncontrado) as e:
        raise _error(e) from e


@router.post("/fondos", response_model=AsientoOut, status_code=201)
async def mover_fondos(data: FondosIn, current_user: User = Depends(require_contabilidad)):
    try:
        return AsientoOut.de(await fondos_service().registrar(
            current_user.tenant_id, data.tipo, data.monto, data.fecha, data.referencia, data.sucursal_id, data.comision,
            str(current_user.id), _nombre(current_user),
        ))
    except (ContabilidadError, RecursoNoEncontrado) as e:
        raise _error(e) from e


# ── Libros auxiliares ────────────────────────────────────────────────────────

@router.get("/auxiliares/{tipo}", response_model=AuxiliarOut)
async def libro_auxiliar(tipo: Literal["clientes", "proveedores"], current_user: User = Depends(require_contabilidad)):
    return await auxiliares_service().por_tercero(current_user.tenant_id, clientes=tipo == "clientes")
