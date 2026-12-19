"""Planes de comida prepagados como ingreso diferido (Fase 3b del módulo contable).

- Al venderse: se crea cada plan con su valor (la parte del total del ticket que
  le corresponde) y se pasa ese valor de Ventas a Ingresos diferidos.
- Por cada comida entregada: se reconoce valor/comidas como venta; la última
  comida toma el resto, para que el diferido del plan quede exactamente en cero.
- Al anular la venta: si el cliente ya consumió comidas, se rechaza (409); si no,
  los planes se cancelan y su diferimiento se revierte. Una corrección de método
  de pago (ERROR_COBRO) conserva los planes y los pasa a la venta nueva.
"""
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from fastapi import HTTPException

from app.application.services.contabilidad.borrador import CERO, redondear
from app.application.services.contabilidad.integracion import ContabilidadIntegracion
from app.domain.models.base import DecimalMoney
from app.domain.models.client_meal_plan import ClientMealPlan, ClientMealPlanStatus
from app.domain.models.meal_plan_template import MealPlanTemplate
from app.domain.models.meal_schedule import MealSchedule, MealScheduleStatus


def _d(valor) -> Decimal:
    if valor is None:
        return CERO
    if hasattr(valor, "to_decimal"):
        return valor.to_decimal()
    return Decimal(str(valor))


def valor_unitario_en_venta(sale, producto_id: str) -> Decimal:
    """Parte del total cobrado que corresponde a UNA unidad del producto.

    El total de la venta ya trae descuentos globales: se reparte en proporción
    al subtotal de cada línea (mismo total que se acreditó a Ventas).
    """
    subtotales = sum((_d(i.subtotal) for i in sale.items), CERO)
    if subtotales <= CERO:
        return CERO
    lineas = [i for i in sale.items if i.producto_id == producto_id]
    cantidad = sum((Decimal(str(i.cantidad)) for i in lineas), CERO)
    if cantidad <= CERO:
        return CERO
    subtotal = sum((_d(i.subtotal) for i in lineas), CERO)
    return _d(sale.total) * (subtotal / subtotales) / cantidad


async def crear_planes_desde_venta(sale, planes: list[tuple[str, float, str]], tenant_id: str, user, session) -> None:
    if not planes:
        return
    if not sale.cliente_id:
        raise HTTPException(status_code=400, detail="No puedes vender un Plan sin asignar la venta a un cliente.")
    for template_id, cantidad_vendida, producto_id in planes:
        template = await MealPlanTemplate.find_one(
            {"_id": _oid(str(template_id)), "tenant_id": tenant_id}, session=session
        )
        if not template:
            raise HTTPException(status_code=404, detail=f"Plantilla de Plan {template_id} no encontrada.")
        valor = redondear(valor_unitario_en_venta(sale, producto_id))
        ahora = datetime.now(UTC)
        for _ in range(int(cantidad_vendida)):
            plan = ClientMealPlan(
                tenant_id=tenant_id, cliente_id=sale.cliente_id, template_id=str(template_id), sale_id=str(sale.id),
                sucursal_id=sale.sucursal_id, fecha_inicio=ahora,
                fecha_fin_estimada=ahora + timedelta(days=template.dias_vigencia),
                comidas_totales=template.cantidad_comidas, comidas_consumidas=0,
                valor_diferido=DecimalMoney(str(valor)),
            )
            await plan.insert(session=session)
            await ContabilidadIntegracion.registrar_diferimiento_plan(plan, valor, sale.sucursal_id, user, session)


def _oid(valor: str):
    from beanie import PydanticObjectId

    try:
        return PydanticObjectId(valor)
    except Exception as e:
        raise HTTPException(status_code=404, detail=f"Plantilla de Plan {valor} no encontrada.") from e


async def anular_planes_de_venta(sale, motivo: str, user, session) -> None:
    planes = await ClientMealPlan.find(
        {"tenant_id": sale.tenant_id, "sale_id": str(sale.id), "estado": {"$ne": ClientMealPlanStatus.CANCELADO.value}},
        session=session,
    ).to_list()
    if any(p.comidas_consumidas > 0 for p in planes):
        raise HTTPException(
            status_code=409,
            detail="La venta incluye un plan con comidas ya entregadas; no se puede anular.",
        )
    for plan in planes:
        plan.estado = ClientMealPlanStatus.CANCELADO
        await plan.save(session=session)
        await ContabilidadIntegracion.revertir_diferimiento_plan(plan, motivo, user, session)
    if planes:
        # Los bowls pendientes de un plan anulado ya no se pueden entregar.
        await MealSchedule.get_pymongo_collection().update_many(
            {"tenant_id": sale.tenant_id, "client_meal_plan_id": {"$in": [str(p.id) for p in planes]},
             "estado": MealScheduleStatus.PROGRAMADO.value},
            {"$set": {"estado": MealScheduleStatus.CANCELADO.value}},
            session=session,
        )


async def reasignar_planes(sale, nueva_sale_id: str, session) -> None:
    await ClientMealPlan.get_pymongo_collection().update_many(
        {"tenant_id": sale.tenant_id, "sale_id": str(sale.id)},
        {"$set": {"sale_id": nueva_sale_id}},
        session=session,
    )


async def reconocer_comida(plan, schedule_id: str, user, session) -> None:
    """Llamar después de sumar la comida a `comidas_consumidas` y antes de guardar el plan."""
    valor = redondear(_d(plan.valor_diferido))
    if valor <= CERO or not plan.comidas_totales:
        return  # plan anterior a la Fase 3b o asignado sin venta: no hay diferido que reconocer
    reconocido = redondear(_d(plan.ingreso_reconocido))
    if plan.comidas_consumidas >= plan.comidas_totales:
        monto = valor - reconocido
    else:
        monto = min(redondear(valor / plan.comidas_totales), valor - reconocido)
    if monto <= CERO:
        return
    plan.ingreso_reconocido = DecimalMoney(str(reconocido + monto))
    await ContabilidadIntegracion.registrar_consumo_plan(plan, schedule_id, monto, datetime.now(UTC), user, session)
