from typing import Dict, Any, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from app.application.services.production_service import ProductionService
from app.dependencies import get_production_service
from app.domain.models.user import User
from app.domain.models.meal_schedule import MealScheduleStatus, MealSchedule
from app.infrastructure.auth import get_current_active_user, require_roles
from app.domain.models.user import UserRole

# Quienes operan la cocina: entregar o reprogramar mueve stock y reconoce ingresos del plan.
_ROLES_PRODUCCION = [UserRole.SUPERADMIN, UserRole.ADMIN_MATRIZ, UserRole.ADMIN_SUCURSAL, UserRole.CAJERO]

router = APIRouter()

class UpdateScheduleRequest(BaseModel):
    recetas_ids: Optional[List[str]] = None
    estado: Optional[MealScheduleStatus] = None
    motivo_postergacion: Optional[str] = None

@router.get("/production/daily-report")
async def get_daily_production_report(
    fecha: str = Query(..., description="Fecha en formato YYYY-MM-DD"),
    current_user: User = Depends(get_current_active_user),
    service: ProductionService = Depends(get_production_service)
):
    tenant_id = current_user.tenant_id or "default"
    sucursal_id = current_user.sucursal_id or "default"
    return await service.get_daily_production_report(tenant_id, sucursal_id, fecha)

@router.put("/production/schedules/{schedule_id}")
async def update_meal_schedule(
    schedule_id: str,
    data: UpdateScheduleRequest,
    current_user: User = Depends(require_roles(_ROLES_PRODUCCION)),
    service: ProductionService = Depends(get_production_service)
):
    tenant_id = current_user.tenant_id or "default"
    return await service.update_meal_schedule(
        tenant_id=tenant_id,
        schedule_id=schedule_id,
        recetas_ids=data.recetas_ids,
        estado=data.estado,
        motivo_postergacion=data.motivo_postergacion
    )

@router.post("/production/schedules/{schedule_id}/deliver")
async def mark_schedule_as_delivered(
    schedule_id: str,
    current_user: User = Depends(require_roles(_ROLES_PRODUCCION)),
    service: ProductionService = Depends(get_production_service)
):
    tenant_id = current_user.tenant_id or "default"
    sucursal_id = current_user.sucursal_id
    if not sucursal_id:
        raise HTTPException(status_code=400, detail="Tu usuario no tiene sucursal asignada para descontar ingredientes")
    return await service.mark_as_delivered(tenant_id, sucursal_id, schedule_id, current_user)

from app.domain.models.cliente import Cliente
from app.domain.models.recipe import Recipe

@router.get("/production/schedules")
async def list_meal_schedules(
    cliente_id: Optional[str] = None,
    fecha_programada: Optional[str] = None,
    estado: Optional[str] = None,
    current_user: User = Depends(get_current_active_user)
):
    tenant_id = current_user.tenant_id or "default"
    filters = [MealSchedule.tenant_id == tenant_id]
    
    if cliente_id:
        filters.append(MealSchedule.cliente_id == cliente_id)
    if fecha_programada:
        filters.append(MealSchedule.fecha_programada == fecha_programada)
    if estado:
        filters.append(MealSchedule.estado == estado)
        
    schedules = await MealSchedule.find(*filters).sort("fecha_programada").to_list()
    
    result = []
    for s in schedules:
        client = await Cliente.find_one(Cliente.id == _oid_o_none(s.cliente_id), Cliente.tenant_id == tenant_id)
        s_dump = s.model_dump()
        s_dump["_id"] = str(s.id)
        s_dump["client_name"] = client.nombre if client else "Cliente Desconocido"
        
        recipe_names = []
        for rid in s.recetas_ids:
            r = await Recipe.find_one(Recipe.id == _oid_o_none(rid), Recipe.tenant_id == tenant_id)
            if r:
                recipe_names.append(r.nombre)
        s_dump["recipe_names"] = recipe_names
        result.append(s_dump)
        
    return result

class CreateScheduleRequest(BaseModel):
    cliente_id: str
    client_meal_plan_id: str
    fecha_programada: str  # YYYY-MM-DD
    recetas_ids: List[str]

def _oid_o_none(valor: str):
    from bson import ObjectId
    return ObjectId(valor) if ObjectId.is_valid(valor) else None


@router.post("/production/schedules")
async def create_meal_schedule(
    data: CreateScheduleRequest,
    current_user: User = Depends(require_roles(_ROLES_PRODUCCION))
):
    tenant_id = current_user.tenant_id or "default"
    from app.domain.models.client_meal_plan import ClientMealPlan, ClientMealPlanStatus

    plan = await ClientMealPlan.find_one(
        ClientMealPlan.id == _oid_o_none(data.client_meal_plan_id), ClientMealPlan.tenant_id == tenant_id
    )
    if not plan:
        raise HTTPException(status_code=404, detail="Plan de comida de cliente no encontrado")
    if plan.estado != ClientMealPlanStatus.ACTIVO:
        raise HTTPException(status_code=409, detail=f"El plan está {plan.estado.value}: no se pueden programar comidas")
    if data.cliente_id != plan.cliente_id:
        raise HTTPException(status_code=400, detail="El cliente no corresponde al plan")
    pendientes = await MealSchedule.find(
        MealSchedule.tenant_id == tenant_id, MealSchedule.client_meal_plan_id == str(plan.id),
        MealSchedule.estado == MealScheduleStatus.PROGRAMADO,
    ).count()
    if pendientes >= plan.comidas_totales - plan.comidas_consumidas:
        raise HTTPException(status_code=409, detail="El plan ya tiene programadas todas sus comidas disponibles")
    if data.recetas_ids:
        ids = [_oid_o_none(r) for r in data.recetas_ids]
        validas = await Recipe.find({"_id": {"$in": [i for i in ids if i]}, "tenant_id": tenant_id}).count()
        if None in ids or validas != len(set(data.recetas_ids)):
            raise HTTPException(status_code=400, detail="Alguna receta no existe")

    schedule = MealSchedule(
        tenant_id=tenant_id,
        cliente_id=plan.cliente_id,
        client_meal_plan_id=data.client_meal_plan_id,
        fecha_programada=data.fecha_programada,
        recetas_ids=data.recetas_ids,
        estado=MealScheduleStatus.PROGRAMADO
    )
    await schedule.create()
    return schedule
