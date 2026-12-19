"""Fase 3b: planes de comida prepagados como ingreso diferido (requiere replica set)."""
import uuid
from decimal import Decimal
from types import SimpleNamespace as NS  # noqa: N814

import pytest
from bson import ObjectId
from fastapi import HTTPException

from app.application.services.contabilidad import reglas
from app.application.services.planes_contabilidad import valor_unitario_en_venta
from app.application.services.sales_service import SalesService
from app.dependencies import get_production_service
from app.domain.models.caja import CajaMovimiento, CajaSesion, EstadoSesion
from app.domain.models.client_meal_plan import ClientMealPlan
from app.domain.models.cliente import Cliente
from app.domain.models.contabilidad import (
    AsientoContable,
    ConfigContable,
    CuentaContable,
    MayorMovimiento,
    SecuenciaContable,
)
from app.domain.models.inventario import Inventario, InventoryLog
from app.domain.models.meal_plan_template import MealPlanTemplate
from app.domain.models.meal_schedule import MealSchedule
from app.domain.models.product import Product
from app.domain.models.sale import Sale
from app.domain.models.user import User, UserRole
from app.domain.schemas.sale import PagoIn, SaleCreate, SaleItemIn

D = Decimal


def test_regla_diferimiento_y_consumo_cuadran():
    plan = NS(id=ObjectId(), comidas_totales=3, cliente_id="C1")
    for b in (reglas.asiento_diferimiento_plan(plan, D("100"), "S1", None),
              reglas.asiento_consumo_plan(plan, "sch1", D("33.33"), "S1", None)):
        assert sum(ln.debe for ln in b.lineas) == sum(ln.haber for ln in b.lineas) > 0


def test_regla_valor_unitario_reparte_descuento_global():
    sale = NS(total=D("90"), items=[NS(producto_id="plan", cantidad=2, subtotal=D("80")),
                                    NS(producto_id="otro", cantidad=1, subtotal=D("20"))])
    assert valor_unitario_en_venta(sale, "plan") == D("36")  # 90 * 80/100 / 2


@pytest.fixture(autouse=True)
async def require_replica_set(request):
    if request.node.name.startswith("test_regla_"):
        return
    import tests.conftest as tc

    if not tc.MONGODB_AVAILABLE:
        pytest.skip("MongoDB no disponible en este entorno")
    from app.infrastructure.db import get_client

    if not (await get_client().admin.command("hello")).get("setName"):
        pytest.skip("Requiere replica set (transacciones)")


@pytest.fixture
async def esc():
    t = f"tenant_plan_{uuid.uuid4().hex[:8]}"
    user = User.model_construct(id=ObjectId(), username="caja", full_name="Caja", tenant_id=t, sucursal_id="SUC1",
                                role=UserRole.ADMIN_MATRIZ, hashed_password="x", is_active=True)
    tpl = MealPlanTemplate(tenant_id=t, nombre="Plan 3 almuerzos", cantidad_comidas=3, dias_vigencia=30)
    await tpl.insert()
    prod = Product(tenant_id=t, descripcion="Plan 3 almuerzos", categoria_id="CAT", precio_venta=D("100.00"),
                   costo_producto=D("0"), tipo_item="SERVICIO", meal_plan_template_id=str(tpl.id))
    await prod.insert()
    await CajaSesion(tenant_id=t, sucursal_id="SUC1", cajero_id=str(user.id), cajero_name="Caja",
                     estado=EstadoSesion.ABIERTA).insert()
    cli = Cliente(tenant_id=t, nombre="ANA", nit_ci=uuid.uuid4().hex[:8])
    await cli.insert()
    yield NS(tenant=t, user=user, prod=prod, cli=cli)
    for m in (AsientoContable, MayorMovimiento, SecuenciaContable, ConfigContable, CuentaContable, Sale, Product,
              Inventario, InventoryLog, CajaSesion, CajaMovimiento, Cliente, MealPlanTemplate, ClientMealPlan,
              MealSchedule):
        await m.get_pymongo_collection().delete_many({"tenant_id": t})


async def _saldo(tenant, codigo) -> Decimal:
    total = D("0")
    for m in await MayorMovimiento.find({"tenant_id": tenant, "cuenta_codigo": codigo}).to_list():
        total += m.debe - m.haber
    return total


async def _vender_plan(e) -> Sale:
    return await SalesService.create_sale(SaleCreate(
        sucursal_id="SUC1", items=[SaleItemIn(producto_id=str(e.prod.id), cantidad=1, precio_unitario=100.0)],
        pagos=[PagoIn(metodo="EFECTIVO", monto=100.0)], cliente_id=str(e.cli.id),
        idempotency_key=uuid.uuid4().hex, confirm_duplicate=True,
    ), e.user)


async def _entregar(e, plan) -> None:
    sch = MealSchedule(tenant_id=e.tenant, cliente_id=str(e.cli.id), client_meal_plan_id=str(plan.id),
                       fecha_programada="2026-12-20")
    await sch.insert()
    await get_production_service().mark_as_delivered(e.tenant, "SUC1", str(sch.id), e.user)


async def test_plan_vendido_se_difiere_y_se_reconoce_por_comida(esc):
    await _vender_plan(esc)
    assert await _saldo(esc.tenant, "4.1") == D("0.00")
    assert await _saldo(esc.tenant, "2.1.4") == D("-100.00")
    plan = await ClientMealPlan.find_one({"tenant_id": esc.tenant})
    assert D(str(plan.valor_diferido)) == D("100.00")

    for _ in range(3):
        await _entregar(esc, plan)
    plan = await ClientMealPlan.get(plan.id)
    assert plan.comidas_consumidas == 3 and plan.estado.value == "FINALIZADO"
    assert await _saldo(esc.tenant, "2.1.4") == D("0.00")  # 33.33 + 33.33 + 33.34
    assert await _saldo(esc.tenant, "4.1") == D("-100.00")


async def test_anular_venta_de_plan_sin_consumo_revierte_y_con_consumo_se_rechaza(esc):
    sale = await _vender_plan(esc)
    await SalesService.anular_sale(str(sale.id), esc.user, motivo="DEVOLUCION_CLIENTE", notas="test")
    plan = await ClientMealPlan.find_one({"tenant_id": esc.tenant})
    assert plan.estado.value == "CANCELADO"
    assert await _saldo(esc.tenant, "2.1.4") == D("0.00")
    assert await _saldo(esc.tenant, "4.1") == D("0.00")

    sale2 = await _vender_plan(esc)
    plan2 = await ClientMealPlan.find_one({"tenant_id": esc.tenant, "sale_id": str(sale2.id)})
    await _entregar(esc, plan2)
    with pytest.raises(HTTPException) as e:
        await SalesService.anular_sale(str(sale2.id), esc.user, motivo="DEVOLUCION_CLIENTE", notas="test")
    assert e.value.status_code == 409
    assert not (await Sale.get(sale2.id)).anulada


async def test_correccion_de_metodo_de_pago_conserva_el_plan(esc):
    sale = await _vender_plan(esc)
    await SalesService.anular_sale(str(sale.id), esc.user, motivo="ERROR_COBRO", notas="era QR",
                                   metodo_pago_correcto="QR")
    plan = await ClientMealPlan.find_one({"tenant_id": esc.tenant})
    assert plan.estado.value == "ACTIVO" and plan.sale_id != str(sale.id)
    assert await _saldo(esc.tenant, "2.1.4") == D("-100.00")
    assert await _saldo(esc.tenant, "4.1") == D("0.00")


async def test_plan_anulado_no_permite_entregar_comidas_pendientes(esc):
    sale = await _vender_plan(esc)
    plan = await ClientMealPlan.find_one({"tenant_id": esc.tenant})
    sch = MealSchedule(tenant_id=esc.tenant, cliente_id=str(esc.cli.id), client_meal_plan_id=str(plan.id),
                       fecha_programada="2026-12-21")
    await sch.insert()
    await SalesService.anular_sale(str(sale.id), esc.user, motivo="DEVOLUCION_CLIENTE", notas="test")
    assert (await MealSchedule.get(sch.id)).estado.value == "CANCELADO"
    with pytest.raises(HTTPException) as e:
        await get_production_service().mark_as_delivered(esc.tenant, "SUC1", str(sch.id), esc.user)
    assert e.value.status_code == 409
    assert await _saldo(esc.tenant, "2.1.4") == D("0.00")
    assert await _saldo(esc.tenant, "4.1") == D("0.00")


async def test_entrega_repetida_no_reconoce_dos_veces(esc):
    await _vender_plan(esc)
    plan = await ClientMealPlan.find_one({"tenant_id": esc.tenant})
    sch = MealSchedule(tenant_id=esc.tenant, cliente_id=str(esc.cli.id), client_meal_plan_id=str(plan.id),
                       fecha_programada="2026-12-21")
    await sch.insert()
    svc = get_production_service
    import asyncio
    res = await asyncio.gather(
        *(svc().mark_as_delivered(esc.tenant, "SUC1", str(sch.id), esc.user) for _ in range(3)),
        return_exceptions=True,
    )
    assert sum(1 for r in res if not isinstance(r, Exception)) == 1
    plan = await ClientMealPlan.get(plan.id)
    assert plan.comidas_consumidas == 1
    assert await _saldo(esc.tenant, "4.1") == D("-33.33")
