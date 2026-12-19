"""Fase 3b: pagos a proveedores y anulación de compras (requiere replica set)."""
import uuid
from decimal import Decimal
from types import SimpleNamespace as NS  # noqa: N814

import pytest
from bson import ObjectId
from fastapi import HTTPException

from app.application.services.anulacion_compra_service import AnulacionCompraService
from app.application.services.compra_service import CompraService
from app.application.services.contabilidad import reglas
from app.application.services.contabilidad.borrador import ContabilidadError
from app.application.services.contabilidad.fabrica import reportes_contables_service
from app.application.services.cuentas_por_pagar_service import CuentasPorPagarService
from app.domain.models.caja import CajaMovimiento, CajaSesion
from app.domain.models.compra import PurchaseReception, PurchaseReceptionItem
from app.domain.models.contabilidad import (
    AsientoContable,
    ConfigContable,
    CuentaContable,
    MayorMovimiento,
    SecuenciaContable,
)
from app.domain.models.cuenta_por_pagar import CuentaPorPagar
from app.domain.models.inventario import Inventario, InventoryLog
from app.domain.models.product import Product
from app.domain.models.sucursal import Sucursal
from app.domain.models.user import User, UserRole

D = Decimal


# ── Reglas puras ────────────────────────────────────────────────────────────

def test_regla_pago_proveedor_cuadra_y_usa_clave_por_transaccion():
    cxp = NS(id=ObjectId(), proveedor_nombre="Cacao SRL", numero_documento="F-1", sucursal_id="S1", proveedor_id="P1")
    pago = NS(id_transaccion="tx1", fecha_pago=None, monto=D("50.005"), metodo_pago="QR")
    b = reglas.asiento_pago_proveedor(cxp, pago)
    assert b.clave_idempotencia == f"PAGO_PROVEEDOR:{cxp.id}:tx1"
    debe = next(ln for ln in b.lineas if ln.debe)
    haber = next(ln for ln in b.lineas if ln.haber)
    assert debe.rol.value == "CXP_PROVEEDORES" and debe.tercero_id == "P1" and debe.debe == D("50.01")
    assert haber.rol.value == "BANCO_QR" and haber.haber == D("50.01")

    with pytest.raises(ContabilidadError):
        reglas.asiento_pago_proveedor(cxp, NS(id_transaccion="t", fecha_pago=None, monto=D(1), metodo_pago="CHEQUE"))


# ── Integración ─────────────────────────────────────────────────────────────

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
async def ctx():
    t = f"tenant_prov_{uuid.uuid4().hex[:10]}"
    suc = Sucursal(tenant_id=t, nombre="Sucursal Prado", ciudad="La Paz", direccion="Av. 16 de Julio")
    await suc.insert()
    prod = Product(tenant_id=t, descripcion="Cacao 1kg", categoria_id="cat", costo_producto=D("10.00"), precio_venta=D("25.00"))
    await prod.insert()
    await Inventario(tenant_id=t, sucursal_id=str(suc.id), producto_id=str(prod.id), cantidad=5).insert()
    user = User(id=ObjectId(), username="admin", full_name="Admin", tenant_id=t, role=UserRole.ADMIN_MATRIZ,
                is_active=True, hashed_password="pw", sucursal_id="CENTRAL")
    yield NS(tenant=t, suc=str(suc.id), prod=str(prod.id), user=user)
    modelos = (AsientoContable, MayorMovimiento, SecuenciaContable, ConfigContable, CuentaContable, Inventario,
               InventoryLog, Product, Sucursal, PurchaseReception, CuentaPorPagar, CajaSesion, CajaMovimiento)
    for m in modelos:
        await m.get_pymongo_collection().delete_many({"tenant_id": t})


async def _saldo(tenant, codigo) -> Decimal:
    r = await reportes_contables_service().sumas_y_saldos(tenant, None, None)
    assert r.cuadra
    fila = next((f for f in r.filas if f.codigo == codigo), None)
    return fila.saldo if fila else D("0.00")


async def _stock(c) -> float:
    inv = await Inventario.find_one({"tenant_id": c.tenant, "sucursal_id": c.suc, "producto_id": c.prod})
    return inv.cantidad if inv else 0


async def _comprar(c, metodo="CREDITO", cantidad=20, costo="10.00") -> PurchaseReception:
    total = D(costo) * cantidad
    rec = PurchaseReception(
        tenant_id=c.tenant, sucursal_id=c.suc, proveedor_id="prov1", proveedor_nombre="Cacao SRL",
        numero_documento=f"F-{uuid.uuid4().hex[:6]}", total_real=total, metodo_pago=metodo, creado_por="",
        detalles=[PurchaseReceptionItem(
            producto_id=c.prod, nombre_producto="Cacao 1kg", codigo_producto="CAC",
            cantidad_recibida=cantidad, costo_unitario_real=D(costo), subtotal=total,
        )],
    )
    return await CompraService().confirm_purchase_reception(rec, str(c.user.id), "Admin")


async def _cxp(c, rec) -> CuentaPorPagar:
    return await CuentaPorPagar.find_one({"tenant_id": c.tenant, "purchase_reception_id": str(rec.id)})


async def _abrir_caja(c) -> CajaSesion:
    sesion = CajaSesion(tenant_id=c.tenant, sucursal_id=c.suc, cajero_id="c1", cajero_name="Caja")
    await sesion.insert()
    return sesion


async def test_pago_parcial_y_total_baja_la_deuda_contra_banco_y_caja(ctx):
    await _abrir_caja(ctx)
    rec = await _comprar(ctx)
    cxp = await _cxp(ctx, rec)
    assert abs(await _saldo(ctx.tenant, "2.1.1")) == D("200.00")

    cxp = await CuentasPorPagarService.registrar_pago(
        ctx.tenant, str(cxp.id), monto=D("50"), metodo="QR", referencia="Op 123", user=ctx.user
    )
    assert cxp.estado.value == "PARCIAL" and D(str(cxp.saldo_pendiente)) == D("150")
    assert abs(await _saldo(ctx.tenant, "2.1.1")) == D("150.00")
    assert await _saldo(ctx.tenant, "1.1.4") == D("-50.00")
    assert (await PurchaseReception.get(rec.id)).estado_pago == "PARCIAL"

    cxp = await CuentasPorPagarService.registrar_pago(
        ctx.tenant, str(cxp.id), monto=D("150"), metodo="efectivo", referencia=None, user=ctx.user
    )
    assert cxp.estado.value == "PAGADO" and len(cxp.pagos) == 2
    assert cxp.pagos[0].id_transaccion != cxp.pagos[1].id_transaccion
    assert await _saldo(ctx.tenant, "2.1.1") == D("0.00")
    assert await _saldo(ctx.tenant, "1.1.1") == D("-150.00")
    assert (await PurchaseReception.get(rec.id)).estado_pago == "PAGADO"

    with pytest.raises(HTTPException) as e:
        await CuentasPorPagarService.registrar_pago(ctx.tenant, str(cxp.id), monto=D("1"), metodo="QR", referencia=None, user=ctx.user)
    assert e.value.status_code == 409


async def test_pago_invalido_no_registra_nada(ctx):
    cxp = await _cxp(ctx, await _comprar(ctx))
    casos = [(D("200.01"), "QR"), (D("0"), "QR"), (D("NaN"), "QR"), (D("10"), "CHEQUE")]
    for monto, metodo in casos:
        with pytest.raises(HTTPException) as e:
            await CuentasPorPagarService.registrar_pago(ctx.tenant, str(cxp.id), monto=monto, metodo=metodo, referencia=None, user=ctx.user)
        assert e.value.status_code == 400
    with pytest.raises(HTTPException) as e:
        await CuentasPorPagarService.registrar_pago("otro_tenant", str(cxp.id), monto=D("1"), metodo="QR", referencia=None, user=ctx.user)
    assert e.value.status_code == 404
    assert (await CuentaPorPagar.get(cxp.id)).pagos == []


async def test_pago_en_efectivo_deja_egreso_en_caja_abierta(ctx):
    cxp = await _cxp(ctx, await _comprar(ctx))
    with pytest.raises(HTTPException) as e:  # sin caja abierta no se paga en efectivo
        await CuentasPorPagarService.registrar_pago(ctx.tenant, str(cxp.id), monto=D("80"), metodo="EFECTIVO", referencia=None, user=ctx.user)
    assert e.value.status_code == 409
    sesion = await _abrir_caja(ctx)
    await CuentasPorPagarService.registrar_pago(ctx.tenant, str(cxp.id), monto=D("80"), metodo="EFECTIVO", referencia=None, user=ctx.user)
    movs = await CajaMovimiento.find({"tenant_id": ctx.tenant, "sesion_id": str(sesion.id)}).to_list()
    assert len(movs) == 1 and movs[0].tipo == "EGRESO" and D(str(movs[0].monto)) == D("80")
    # El movimiento de caja no genera un segundo asiento: solo el del pago.
    assert await _saldo(ctx.tenant, "1.1.1") == D("-80.00")


async def test_admin_de_otra_sucursal_no_paga_ni_ve_deudas_ajenas(ctx):
    cxp = await _cxp(ctx, await _comprar(ctx))
    ajeno = User(id=ObjectId(), username="suc", full_name="Suc", tenant_id=ctx.tenant, role=UserRole.ADMIN_SUCURSAL,
                 is_active=True, hashed_password="pw", sucursal_id=str(ObjectId()))
    with pytest.raises(HTTPException) as e:
        await CuentasPorPagarService.registrar_pago(ctx.tenant, str(cxp.id), monto=D("1"), metodo="QR", referencia=None, user=ajeno)
    assert e.value.status_code == 403
    assert await CuentasPorPagarService.listar(ctx.tenant, ajeno, sucursal_id=ctx.suc) == []
    assert len(await CuentasPorPagarService.listar(ctx.tenant, ctx.user, estado="ABIERTAS")) == 1


async def test_anular_compra_a_credito_revierte_stock_deuda_y_asiento(ctx):
    rec = await _comprar(ctx)
    assert await _stock(ctx) == 25
    anulada = await AnulacionCompraService.anular(ctx.tenant, str(rec.id), "Factura duplicada", ctx.user)
    assert anulada.estado == "ANULADA" and anulada.estado_pago == "ANULADO"
    assert await _stock(ctx) == 5
    assert (await _cxp(ctx, rec)).estado.value == "CANCELADO"
    assert await _saldo(ctx.tenant, "1.1.3") == D("0.00")
    assert await _saldo(ctx.tenant, "2.1.1") == D("0.00")
    log = await InventoryLog.find_one({"tenant_id": ctx.tenant, "referencia_id": str(rec.id), "tipo_movimiento": "ANULACION"})
    assert log and log.cantidad_movida == -20 and log.stock_resultante == 5

    with pytest.raises(HTTPException) as e:
        await AnulacionCompraService.anular(ctx.tenant, str(rec.id), "otra vez", ctx.user)
    assert e.value.status_code == 409


async def test_no_se_anula_si_la_mercaderia_ya_salio_o_hay_pagos(ctx):
    rec = await _comprar(ctx)
    await Inventario.get_pymongo_collection().update_one(
        {"tenant_id": ctx.tenant, "sucursal_id": ctx.suc, "producto_id": ctx.prod}, {"$set": {"cantidad": 10}}
    )
    with pytest.raises(HTTPException) as e:
        await AnulacionCompraService.anular(ctx.tenant, str(rec.id), "Error de carga", ctx.user)
    assert e.value.status_code == 409
    assert (await PurchaseReception.get(rec.id)).estado == "ACTIVA"
    assert (await _cxp(ctx, rec)).estado.value == "PENDIENTE"

    rec2 = await _comprar(ctx, cantidad=2)
    await CuentasPorPagarService.registrar_pago(
        ctx.tenant, str((await _cxp(ctx, rec2)).id), monto=D("5"), metodo="QR", referencia=None, user=ctx.user
    )
    with pytest.raises(HTTPException) as e:
        await AnulacionCompraService.anular(ctx.tenant, str(rec2.id), "Error de carga", ctx.user)
    assert e.value.status_code == 409
    assert await _stock(ctx) == 12


async def test_anular_compra_al_contado_devuelve_el_efectivo_a_la_caja(ctx):
    sesion = await _abrir_caja(ctx)
    rec = await _comprar(ctx, metodo="CONTADO_EFECTIVO", cantidad=3)
    assert await _saldo(ctx.tenant, "1.1.1") == D("-30.00")
    await AnulacionCompraService.anular(ctx.tenant, str(rec.id), "Proveedor devolvió el dinero", ctx.user)
    movs = await CajaMovimiento.find({"tenant_id": ctx.tenant, "sesion_id": str(sesion.id)}).to_list()
    assert sorted(m.tipo for m in movs) == ["EGRESO", "INGRESO"]
    assert await _saldo(ctx.tenant, "1.1.1") == D("0.00")
    assert await _saldo(ctx.tenant, "1.1.3") == D("0.00")


async def test_anular_con_la_caja_original_cerrada_no_inventa_ingreso(ctx):
    sesion = await _abrir_caja(ctx)
    rec = await _comprar(ctx, metodo="CONTADO_QR", cantidad=2)
    await CajaSesion.get_pymongo_collection().update_one({"_id": sesion.id}, {"$set": {"estado": "CERRADA"}})
    nueva = await _abrir_caja(ctx)
    await AnulacionCompraService.anular(ctx.tenant, str(rec.id), "Error de proveedor", ctx.user)
    assert await CajaMovimiento.find({"tenant_id": ctx.tenant, "sesion_id": str(nueva.id)}).count() == 0
    assert await _saldo(ctx.tenant, "1.1.4") == D("0.00")

    # Compra con caja cerrada: no hubo egreso, así que la anulación tampoco reingresa.
    rec2 = await _comprar(ctx, metodo="CONTADO_EFECTIVO", cantidad=1)
    await CajaMovimiento.get_pymongo_collection().delete_many({"tenant_id": ctx.tenant, "referencia_id": str(rec2.id)})
    await AnulacionCompraService.anular(ctx.tenant, str(rec2.id), "Error de carga", ctx.user)
    assert await CajaMovimiento.find({"tenant_id": ctx.tenant, "tipo": "INGRESO"}).count() == 0


async def test_pago_de_deuda_sin_asiento_de_compra_no_descuadra_cxp(ctx):
    # Deuda anterior a la Fase 1: existe la CxP pero no el asiento COMPRA.
    cxp = CuentaPorPagar(
        tenant_id=ctx.tenant, sucursal_id=ctx.suc, proveedor_id="prov1", proveedor_nombre="Cacao SRL",
        purchase_reception_id=str(ObjectId()), numero_documento="LEG-1", monto_total=D("90"), saldo_pendiente=D("90"),
    )
    await cxp.insert()
    pagada = await CuentasPorPagarService.registrar_pago(
        ctx.tenant, str(cxp.id), monto=D("90"), metodo="TRANSFERENCIA", referencia=None, user=ctx.user
    )
    assert pagada.estado.value == "PAGADO"
    assert await AsientoContable.find({"tenant_id": ctx.tenant, "referencia_tipo": "PAGO_PROVEEDOR"}).count() == 0
    assert await _saldo(ctx.tenant, "2.1.1") == D("0.00")
