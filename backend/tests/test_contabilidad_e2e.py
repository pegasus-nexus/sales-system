"""Flujo real POS → mayor (requiere MongoDB en replica set).

Venta contado, anulación (contraasiento), venta a crédito (CxC), abono y
anulación del abono: el mayor debe cuadrar en cada paso y reflejar el saldo
de clientes. También verifica el modo estricto: si el periodo está cerrado,
la venta NO se registra (ni stock, ni caja, ni venta).
"""
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from bson import ObjectId
from fastapi import HTTPException

from app.application.services.contabilidad.fabrica import plan_cuentas_service
from app.application.services.contabilidad_reportes_service import ContabilidadReportesService
from app.application.services.credito_service import CreditoService
from app.application.services.sales_service import SalesService
from app.domain.models.caja import CajaMovimiento, CajaSesion, EstadoSesion
from app.domain.models.cliente import Cliente
from app.domain.models.contabilidad import (
    AsientoContable,
    ConfigContable,
    CuentaContable,
    EstadoAsiento,
    MayorMovimiento,
    SecuenciaContable,
)
from app.domain.models.credito import CuentaCredito, Deuda, EstadoDeuda, TransaccionCredito
from app.domain.models.inventario import Inventario, InventoryLog
from app.domain.models.product import Product
from app.domain.models.sale import Sale
from app.domain.models.user import User, UserRole
from app.domain.schemas.sale import PagoIn, SaleCreate, SaleItemIn
from app.schemas.credito import AbonoRequestIn

D = Decimal
_LIMPIAR = (
    AsientoContable, MayorMovimiento, SecuenciaContable, ConfigContable, CuentaContable,
    Sale, Product, Inventario, InventoryLog, CajaSesion, CajaMovimiento, Cliente,
    CuentaCredito, Deuda, TransaccionCredito,
)


@pytest.fixture(autouse=True)
async def require_replica_set():
    import tests.conftest as tc

    if not tc.MONGODB_AVAILABLE:
        pytest.skip("MongoDB no disponible en este entorno")
    from app.infrastructure.db import get_client

    hello = await get_client().admin.command("hello")
    if not hello.get("setName"):
        pytest.skip("El flujo de ventas usa transacciones: requiere replica set")


@pytest.fixture
async def escenario():
    tenant = f"tenant_e2e_{uuid.uuid4().hex[:8]}"
    user = User.model_construct(
        id=ObjectId(), username="cajera", full_name="Cajera E2E", tenant_id=tenant,
        sucursal_id="SUC1", role=UserRole.CAJERO, hashed_password="x", is_active=True,
    )
    producto = Product(tenant_id=tenant, descripcion="Torta", categoria_id="CAT",
                       precio_venta=D("25.00"), costo_producto=D("10.00"))
    await producto.insert()
    await Inventario(tenant_id=tenant, sucursal_id="SUC1", producto_id=str(producto.id),
                     cantidad=50, almacen_id="default").insert()
    await CajaSesion(tenant_id=tenant, sucursal_id="SUC1", cajero_id=str(user.id),
                     cajero_name="Cajera E2E", estado=EstadoSesion.ABIERTA).insert()
    cliente = Cliente(tenant_id=tenant, nombre="CLIENTE E2E", nit_ci=uuid.uuid4().hex[:8])
    await cliente.insert()
    yield {"tenant": tenant, "user": user, "producto": producto, "cliente": cliente}
    for model in _LIMPIAR:
        await model.get_pymongo_collection().delete_many({"tenant_id": tenant})


def _venta(esc, cantidad=2, pagos=(("EFECTIVO", 50.0),), cliente=False):
    return SaleCreate(
        sucursal_id="SUC1",
        items=[SaleItemIn(producto_id=str(esc["producto"].id), cantidad=cantidad, precio_unitario=25.0)],
        pagos=[PagoIn(metodo=m, monto=v) for m, v in pagos],
        cliente_id=str(esc["cliente"].id) if cliente else None,
        idempotency_key=uuid.uuid4().hex,
        confirm_duplicate=True,
    )


async def _saldos(tenant: str) -> dict[str, Decimal]:
    out: dict[str, Decimal] = {}
    for m in await MayorMovimiento.find({"tenant_id": tenant}).to_list():
        out[m.cuenta_codigo] = out.get(m.cuenta_codigo, D("0")) + m.debe - m.haber
    assert sum(out.values(), D("0")) == D("0"), "El mayor no cuadra"
    return {k: v for k, v in out.items() if v != 0}


async def test_venta_contado_y_anulacion(escenario):
    t, user = escenario["tenant"], escenario["user"]
    sale = await SalesService.create_sale(_venta(escenario), user)

    asiento = await AsientoContable.find_one({"tenant_id": t, "clave_idempotencia": f"VENTA:{sale.id}"})
    assert asiento is not None and asiento.creado_por_id == str(user.id)
    assert await _saldos(t) == {"1.1.1": D("50.00"), "4.1": D("-50.00"), "5.1": D("20.00"), "1.1.3": D("-20.00")}

    await SalesService.anular_sale(str(sale.id), user, motivo="DEVOLUCION_CLIENTE", notas="test")
    asiento = await AsientoContable.get(asiento.id)
    assert asiento.estado == EstadoAsiento.REVERTIDO
    assert await _saldos(t) == {}


async def test_venta_a_credito_abono_y_anulacion_de_abono(escenario):
    t, user = escenario["tenant"], escenario["user"]
    cliente_id = str(escenario["cliente"].id)
    await SalesService.create_sale(_venta(escenario, pagos=(("EFECTIVO", 10.0), ("CREDITO", 40.0)), cliente=True), user)
    saldos = await _saldos(t)
    assert saldos["1.1.1"] == D("10.00") and saldos["1.1.2"] == D("40.00")  # bug C5 corregido
    cxc = await MayorMovimiento.find_one({"tenant_id": t, "cuenta_codigo": "1.1.2"})
    assert cxc.tercero_id == cliente_id

    cuenta = await CuentaCredito.find_one({"tenant_id": t})
    await CreditoService.registrar_abono(
        str(cuenta.id), AbonoRequestIn(pagos=[{"metodo": "QR", "monto": 15}]), user
    )
    saldos = await _saldos(t)
    assert saldos["1.1.2"] == D("25.00") and saldos["1.1.9"] == D("15.00")

    trans = await TransaccionCredito.find_one({"tenant_id": t, "tipo": "ABONO"})
    await CreditoService.anular_abono(str(trans.id), user, motivo="Error de digitación")
    saldos = await _saldos(t)
    assert saldos["1.1.2"] == D("40.00") and "1.1.9" not in saldos
    # La salida de caja usa un subtipo válido (antes: EGRESO_OTROS → AttributeError).
    egreso = await CajaMovimiento.find_one({"tenant_id": t, "tipo": "EGRESO", "descripcion": {"$regex": "ANULACIÓN"}})
    assert egreso is not None and egreso.subtipo == "INGRESO_QR"


async def test_modo_estricto_venta_no_se_registra_si_no_se_puede_contabilizar(escenario):
    t, user = escenario["tenant"], escenario["user"]
    # La cuenta de VENTAS configurada desapareció: la venta no puede contabilizarse.
    from app.domain.models.contabilidad import ConfigContable
    await plan_cuentas_service().asegurar_plan(t)
    await ConfigContable.get_pymongo_collection().update_one(
        {"tenant_id": t}, {"$set": {"cuentas_por_rol.VENTAS": "9.9.9"}}
    )

    with pytest.raises(HTTPException) as exc:
        await SalesService.create_sale(_venta(escenario), user)
    assert exc.value.status_code == 422 and "9.9.9" in exc.value.detail

    assert await Sale.find({"tenant_id": t}).count() == 0
    assert await CajaMovimiento.find({"tenant_id": t}).count() == 0
    inv = await Inventario.find_one({"tenant_id": t})
    assert inv.cantidad == 50  # el stock no se descontó


async def test_cajero_no_anula_abono_de_otro_cajero(escenario):
    t, user = escenario["tenant"], escenario["user"]
    await SalesService.create_sale(_venta(escenario, pagos=(("CREDITO", 50.0),), cliente=True), user)
    cuenta = await CuentaCredito.find_one({"tenant_id": t})
    await CreditoService.registrar_abono(
        str(cuenta.id), AbonoRequestIn(pagos=[{"metodo": "EFECTIVO", "monto": 10}]), user
    )
    trans = await TransaccionCredito.find_one({"tenant_id": t, "tipo": "ABONO"})

    otro = User.model_construct(
        id=ObjectId(), username="otro", full_name="Otro cajero", tenant_id=t,
        sucursal_id="SUC1", role=UserRole.CAJERO, hashed_password="x", is_active=True,
    )
    await CajaSesion(tenant_id=t, sucursal_id="SUC1", cajero_id=str(otro.id),
                     cajero_name="Otro", estado=EstadoSesion.ABIERTA).insert()
    with pytest.raises(HTTPException) as exc:
        await CreditoService.anular_abono(str(trans.id), otro, motivo="Intento ajeno")
    assert exc.value.status_code == 403

    # Tampoco vale apuntar la transacción desde otra cuenta de crédito.
    with pytest.raises(HTTPException) as exc:
        await CreditoService.anular_abono(str(trans.id), user, motivo="Cuenta cruzada", cuenta_id=str(ObjectId()))
    assert exc.value.status_code == 404


async def _cobros_creditos(tenant: str) -> float:
    ahora = datetime.now(UTC)
    flujo = await ContabilidadReportesService.get_flujo_efectivo(
        tenant, ahora - timedelta(hours=1), ahora + timedelta(hours=1)
    )
    return flujo["operativas"]["cobros_creditos"]


async def test_anular_venta_a_credito_cancela_deuda_y_cxc(escenario):
    t, user = escenario["tenant"], escenario["user"]
    pagos = (("EFECTIVO", 10.0), ("CREDITO", 40.0))
    sale = await SalesService.create_sale(_venta(escenario, pagos=pagos, cliente=True), user)

    await SalesService.anular_sale(str(sale.id), user, motivo="DEVOLUCION_CLIENTE", notas="test")

    assert await _saldos(t) == {}
    deuda = await Deuda.find_one({"tenant_id": t})
    cuenta = await CuentaCredito.find_one({"tenant_id": t})
    assert deuda.estado == EstadoDeuda.ANULADA
    assert D(str(deuda.saldo_pendiente)) == 0 and D(str(cuenta.saldo_total)) == 0
    assert (await Inventario.find_one({"tenant_id": t})).cantidad == 50
    # El reverso no es dinero cobrado, ni se puede anular como si fuera un abono.
    assert await _cobros_creditos(t) == 0
    reverso = await TransaccionCredito.find_one({"tenant_id": t, "tipo": "ABONO"})
    with pytest.raises(HTTPException) as exc:
        await CreditoService.anular_abono(str(reverso.id), user)
    assert exc.value.status_code == 400
    assert await _saldos(t) == {}


async def test_venta_a_credito_con_abono_exige_anular_antes_el_abono(escenario):
    t, user = escenario["tenant"], escenario["user"]
    sale = await SalesService.create_sale(_venta(escenario, pagos=(("CREDITO", 50.0),), cliente=True), user)
    cuenta = await CuentaCredito.find_one({"tenant_id": t})
    await CreditoService.registrar_abono(
        str(cuenta.id), AbonoRequestIn(pagos=[{"metodo": "EFECTIVO", "monto": 15}]), user
    )
    antes = await _saldos(t)
    assert await _cobros_creditos(t) == 15

    with pytest.raises(HTTPException) as exc:
        await SalesService.anular_sale(str(sale.id), user, motivo="DEVOLUCION_CLIENTE", notas="test")
    assert exc.value.status_code == 400 and "15.00" in exc.value.detail
    assert await _saldos(t) == antes
    assert not (await Sale.get(sale.id)).anulada
    assert (await Inventario.find_one({"tenant_id": t})).cantidad == 48

    abono = await TransaccionCredito.find_one({"tenant_id": t, "tipo": "ABONO"})
    await CreditoService.anular_abono(str(abono.id), user)
    await SalesService.anular_sale(str(sale.id), user, motivo="DEVOLUCION_CLIENTE", notas="test")
    assert await _saldos(t) == {}


async def test_corregir_cobro_de_venta_a_credito_deja_solo_el_pago_real(escenario):
    t, user = escenario["tenant"], escenario["user"]
    sale = await SalesService.create_sale(_venta(escenario, pagos=(("CREDITO", 50.0),), cliente=True), user)

    await SalesService.anular_sale(
        str(sale.id), user, motivo="ERROR_COBRO", notas="test", metodo_pago_correcto="EFECTIVO"
    )

    assert await _saldos(t) == {"1.1.1": D("50.00"), "4.1": D("-50.00"), "5.1": D("20.00"), "1.1.3": D("-20.00")}
    assert D(str((await CuentaCredito.find_one({"tenant_id": t})).saldo_total)) == 0
