"""Reportes contables desde el libro mayor (Fase 2).

Mismo control de acceso que el resto del módulo (`require_contabilidad`).
Fechas en días de Bolivia (YYYY-MM-DD); el servicio las convierte a UTC.
"""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.v1.endpoints.contabilidad import require_contabilidad
from app.application.services.contabilidad.borrador import RecursoNoEncontrado
from app.application.services.contabilidad.fabrica import reportes_contables_service
from app.domain.models.user import User
from app.domain.schemas.contabilidad_reportes import (
    BalanceMayorOut,
    EstadoResultadosMayorOut,
    LibroMayorOut,
    SumasYSaldosOut,
)

router = APIRouter()

_MAX_DIAS = 3700  # ~10 años: tope de cordura para un rango


def _validar_rango(desde: date | None, hasta: date | None) -> None:
    if desde and hasta:
        if desde > hasta:
            raise HTTPException(status_code=422, detail="La fecha inicial es posterior a la final.")
        if (hasta - desde).days > _MAX_DIAS:
            raise HTTPException(status_code=422, detail="El rango de fechas es demasiado amplio.")


@router.get("/mayor/sumas-y-saldos", response_model=SumasYSaldosOut)
async def sumas_y_saldos(
    desde: date | None = None,
    hasta: date | None = None,
    sucursal_id: str | None = Query(default=None, max_length=64),
    current_user: User = Depends(require_contabilidad),
):
    """Balance de comprobación de sumas y saldos (cuentas de detalle con movimiento)."""
    _validar_rango(desde, hasta)
    r = await reportes_contables_service().sumas_y_saldos(current_user.tenant_id, desde, hasta, sucursal_id)
    return SumasYSaldosOut.model_validate(r).model_copy(update={"desde": desde, "hasta": hasta})


@router.get("/mayor/estado-resultados", response_model=EstadoResultadosMayorOut)
async def estado_resultados(
    desde: date,
    hasta: date,
    sucursal_id: str | None = Query(default=None, max_length=64),
    current_user: User = Depends(require_contabilidad),
):
    _validar_rango(desde, hasta)
    r = await reportes_contables_service().estado_resultados(current_user.tenant_id, desde, hasta, sucursal_id)
    return EstadoResultadosMayorOut.model_validate(r).model_copy(update={"desde": desde, "hasta": hasta})


@router.get("/mayor/balance-general", response_model=BalanceMayorOut)
async def balance_general(
    corte: date,
    sucursal_id: str | None = Query(default=None, max_length=64),
    current_user: User = Depends(require_contabilidad),
):
    """Situación al cierre del día de corte. La diferencia se informa, nunca se ajusta."""
    b = await reportes_contables_service().balance_general(current_user.tenant_id, corte, sucursal_id)
    return BalanceMayorOut.model_validate(b).model_copy(update={"corte": corte})


@router.get("/mayor/cuentas/{cuenta_id}", response_model=LibroMayorOut)
async def libro_mayor(
    cuenta_id: str,
    desde: date | None = None,
    hasta: date | None = None,
    sucursal_id: str | None = Query(default=None, max_length=64),
    page: int = Query(default=1, ge=1, le=10_000),
    limit: int = Query(default=100, ge=1, le=500),
    current_user: User = Depends(require_contabilidad),
):
    """Libro mayor de una cuenta con saldo inicial y saldo acumulado por movimiento."""
    _validar_rango(desde, hasta)
    try:
        return await reportes_contables_service().libro_mayor(
            current_user.tenant_id, cuenta_id, desde, hasta, sucursal_id, page, limit
        )
    except RecursoNoEncontrado as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
