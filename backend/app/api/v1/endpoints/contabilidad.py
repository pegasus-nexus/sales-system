from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from app.application.services.contabilidad_asientos_service import (
    ContabilidadAsientosService,
)
from app.application.services.contabilidad_reportes_service import (
    ContabilidadReportesService,
)
from app.application.services.contabilidad_service import ContabilidadService
from app.domain.models.user import User, UserRole
from app.infrastructure.auth import get_current_active_user
from app.utils.date_utils import parse_fecha_bolivia

router = APIRouter()

def require_admin(current_user: User = Depends(get_current_active_user)):
    if current_user.role not in [UserRole.SUPERADMIN, UserRole.ADMIN_MATRIZ, UserRole.ADMIN]:
        raise HTTPException(status_code=403, detail="No permissions for accounting module")
    return current_user

class CuentaCreate(BaseModel):
    codigo: str
    nombre: str
    tipo: str
    naturaleza: str
    padre_id: str | None = None
    nivel: int = 1
    es_cuenta_de_detalle: bool = True
    descripcion: str | None = None

class CuentaUpdate(BaseModel):
    nombre: str | None = None
    descripcion: str | None = None
    es_cuenta_de_detalle: bool | None = None

@router.get("/plan-cuentas")
async def get_plan_cuentas(current_user: User = Depends(require_admin)):
    cuentas = await ContabilidadService.get_plan_cuentas(current_user.tenant_id)
    return cuentas

@router.post("/plan-cuentas/seed")
async def seed_plan_cuentas(current_user: User = Depends(require_admin)):
    cuentas = await ContabilidadService.seed_plan_cuentas(current_user.tenant_id, str(current_user.id))
    return cuentas

@router.post("/cuentas")
async def create_cuenta(data: CuentaCreate, current_user: User = Depends(require_admin)):
    cuenta = await ContabilidadService.create_cuenta(current_user.tenant_id, data.model_dump(), str(current_user.id))
    return cuenta

@router.put("/cuentas/{cuenta_id}")
async def update_cuenta(cuenta_id: str, data: CuentaUpdate, current_user: User = Depends(require_admin)):
    cuenta = await ContabilidadService.update_cuenta(current_user.tenant_id, cuenta_id, data.model_dump(exclude_unset=True), str(current_user.id))
    if not cuenta:
        raise HTTPException(status_code=404, detail="Cuenta not found")
    return cuenta

_MAX_RANGO = timedelta(days=366)


def _fecha_param(nombre: str, value: str | None, end_of_day: bool) -> datetime | None:
    """
    Contrato de fechas (America/La_Paz):
    - "YYYY-MM-DD": día calendario en La Paz; inicio = 00:00:00, fin/corte = 23:59:59.999999.
    - ISO completo: naive se interpreta en La Paz; aware respeta su zona.
    Devuelve datetime UTC (aware) para consultar Mongo. Fecha inválida -> 422.
    """
    if value is None or value == "":
        return None
    try:
        return parse_fecha_bolivia(value, end_of_day=end_of_day)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"{nombre}: {exc}") from exc


def _rango(fecha_inicio: str, fecha_fin: str) -> tuple[datetime, datetime]:
    inicio = _fecha_param("fecha_inicio", fecha_inicio, end_of_day=False)
    fin = _fecha_param("fecha_fin", fecha_fin, end_of_day=True)
    if inicio is None or fin is None:
        raise HTTPException(status_code=422, detail="fecha_inicio y fecha_fin son obligatorias")
    if inicio > fin:
        raise HTTPException(status_code=422, detail="fecha_inicio no puede ser posterior a fecha_fin")
    if fin - inicio > _MAX_RANGO:
        raise HTTPException(status_code=422, detail="El rango máximo es de 366 días")
    return inicio, fin


@router.get("/estado-resultados")
async def get_estado_resultados(
    fecha_inicio: str,
    fecha_fin: str,
    sucursal_id: str | None = None,
    current_user: User = Depends(require_admin)
):
    inicio, fin = _rango(fecha_inicio, fecha_fin)
    return await ContabilidadReportesService.get_estado_resultados(
        current_user.tenant_id, inicio, fin, sucursal_id
    )


@router.get("/balance-general")
async def get_balance_general(
    fecha_corte: str,
    sucursal_id: str | None = None,
    current_user: User = Depends(require_admin)
):
    corte = _fecha_param("fecha_corte", fecha_corte, end_of_day=True)
    if corte is None:
        raise HTTPException(status_code=422, detail="fecha_corte es obligatoria")
    return await ContabilidadReportesService.get_balance_general(
        current_user.tenant_id, corte, sucursal_id
    )


@router.get("/flujo-efectivo")
async def get_flujo_efectivo(
    fecha_inicio: str,
    fecha_fin: str,
    sucursal_id: str | None = None,
    current_user: User = Depends(require_admin)
):
    inicio, fin = _rango(fecha_inicio, fecha_fin)
    return await ContabilidadReportesService.get_flujo_efectivo(
        current_user.tenant_id, inicio, fin, sucursal_id
    )


@router.get("/asientos")
async def get_asientos(
    fecha_inicio: str | None = None,
    fecha_fin: str | None = None,
    referencia_tipo: str | None = None,
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=200),
    current_user: User = Depends(require_admin)
):
    inicio = _fecha_param("fecha_inicio", fecha_inicio, end_of_day=False)
    fin = _fecha_param("fecha_fin", fecha_fin, end_of_day=True)
    return await ContabilidadAsientosService.listar_asientos(
        tenant_id=current_user.tenant_id,
        fecha_inicio=inicio,
        fecha_fin=fin,
        referencia_tipo=referencia_tipo,
        page=page,
        limit=limit,
    )
