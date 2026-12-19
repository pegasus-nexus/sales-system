"""Fase 3: asientos de ajustes, conteo físico, traslados y mermas B2B (requiere replica set)."""
import uuid
from decimal import Decimal
from types import SimpleNamespace as NS

import pytest
from bson import Decimal128, ObjectId
from fastapi import HTTPException

from app.application.services.b2b_service import B2BService, MermaInputItem
from app.application.services.contabilidad import reglas
from app.application.services.contabilidad.fabrica import reportes_contables_service
from app.application.services.conteo_fisico_service import ConteoFisicoService
from app.application.services.inventario_service import InventarioService
from app.application.services.traslado_service import TrasladoService
from app.domain.models.b2b import NotaDevolucionMerma
from app.domain.models.cliente import Cliente
from app.domain.models.contabilidad import (
    AsientoContable,
    ConfigContable,
    CuentaContable,
    MayorMovimiento,
    SecuenciaContable,
)
from app.domain.models.conteo_fisico import ConteoFisico, ConteoItem
from app.domain.models.inventario import Inventario, InventoryLog
from app.domain.models.product import Product
from app.domain.models.sucursal import Sucursal
from app.domain.models.traslado import TrasladoInventario
from app.domain.models.user import User, UserRole
from app.domain.schemas.inventario import AjusteInventario
from app.domain.schemas.traslado import (
    TrasladoCreate,
    TrasladoItemCreate,
    TrasladoItemReceive,
    TrasladoReceive,
)
from app.infrastructure.repositories.mongo_conteo_fisico_repository import (
    MongoConteoFisicoRepository,
)

D = Decimal


# ── Reglas puras ────────────────────────────────────────────────────────────

def _cuadra(b):
    return sum((ln.debe for ln in b.lineas), D(0)) == sum((ln.haber for ln in b.lineas), D(0))


def test_regla_ajuste_faltante_y_sobrante():
    b = reglas.asiento_ajuste_inventario(
        fecha=None, sucursal_id="S1", faltante=D("12.50"), sobrante=D("2.00"), descripcion="x",
        referencia_tipo="CONTEO_FISICO", referencia_id="abc",
    )
    roles = [(ln.rol.value, ln.debe, ln.haber) for ln in b.lineas]
    assert ("MERMAS_INVENTARIO", D("12.50"), D("0")) in roles
    assert ("INVENTARIO", D("2.00"), D("0")) in roles
    assert _cuadra(b) and b.clave_idempotencia == "CONTEO_FISICO:abc"

    vacio = reglas.asiento_ajuste_inventario(
        fecha=None, sucursal_id="S1", faltante=D(0), sobrante=D(0), descripcion="x",
        referencia_tipo="AJUSTE_INVENTARIO", referencia_id="z",
    )
    assert vacio.lineas == []  # sin valor no hay hecho contable


def test_regla_traslado_recepcion_con_faltante_cuadra():
    t = NS(id=ObjectId(), sucursal_destino_id="S2")
    b = reglas.asiento_traslado_recepcion(t, D("80.00"), D("20.00"), None)
    assert _cuadra(b)
    haber = [ln for ln in b.lineas if ln.haber]
    assert haber[0].rol.value == "INVENTARIO_EN_TRANSITO" and haber[0].haber == D("100.00")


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
    t = f"tenant_inv_{uuid.uuid4().hex[:10]}"
    suc = Sucursal(tenant_id=t, nombre="Sucursal Prado", ciudad="La Paz", direccion="Av. 16 de Julio")
    await suc.insert()
    prod = Product(tenant_id=t, descripcion="Bombones 250g", categoria_id="cat", costo_producto=D("10.00"), precio_venta=D("25.00"))
    await prod.insert()
    await Inventario(tenant_id=t, sucursal_id="CENTRAL", producto_id=str(prod.id), cantidad=100).insert()
    user = User(id=ObjectId(), username="admin", full_name="Admin", tenant_id=t, role=UserRole.ADMIN_MATRIZ,
                is_active=True, hashed_password="pw", sucursal_id="CENTRAL")
    yield NS(tenant=t, suc=str(suc.id), prod=str(prod.id), user=user)
    modelos = (AsientoContable, MayorMovimiento, SecuenciaContable, ConfigContable, CuentaContable, Inventario,
               InventoryLog, Product, Sucursal, TrasladoInventario, ConteoFisico, NotaDevolucionMerma, Cliente)
    for m in modelos:
        await m.get_pymongo_collection().delete_many({"tenant_id": t})


async def _saldo(tenant, codigo) -> Decimal:
    r = await reportes_contables_service().sumas_y_saldos(tenant, None, None)
    fila = next((f for f in r.filas if f.codigo == codigo), None)
    assert r.cuadra
    return fila.saldo if fila else D("0.00")


async def _stock(tenant, sucursal, prod) -> float:
    inv = await Inventario.find_one({"tenant_id": tenant, "sucursal_id": sucursal, "producto_id": prod})
    return inv.cantidad if inv else 0


async def test_ajuste_manual_salida_y_entrada_contabilizan_al_costo(ctx):
    await InventarioService.ajustar_inventario(
        AjusteInventario(producto_id=ctx.prod, tipo="SALIDA", cantidad=3, notas="rotos"), "CENTRAL", ctx.user
    )
    assert await _stock(ctx.tenant, "CENTRAL", ctx.prod) == 97
    assert await _saldo(ctx.tenant, "5.5") == D("30.00")

    # Fijar a 99 es un sobrante de 2 unidades: neto de diferencias 30 − 20.
    await InventarioService.ajustar_inventario(
        AjusteInventario(producto_id=ctx.prod, tipo="AJUSTE", cantidad=99), "CENTRAL", ctx.user
    )
    assert await _saldo(ctx.tenant, "5.5") == D("10.00")
    assert await _saldo(ctx.tenant, "1.1.3") == D("-10.00")


async def test_traslado_despacho_recepcion_parcial_y_cancelacion(ctx):
    t = await TrasladoService.despachar_traslado(
        TrasladoCreate(sucursal_origen_id="CENTRAL", sucursal_destino_id=ctx.suc,
                       items=[TrasladoItemCreate(producto_id=ctx.prod, cantidad=10)]),
        ctx.user,
    )
    assert await _saldo(ctx.tenant, "1.1.8") == D("100.00")

    await TrasladoService.recibir_traslado(
        str(t.id), TrasladoReceive(items=[TrasladoItemReceive(producto_id=ctx.prod, cantidad_recibida=8)]), ctx.user
    )
    assert await _saldo(ctx.tenant, "1.1.8") == D("0.00")  # el tránsito queda limpio
    assert await _saldo(ctx.tenant, "5.5") == D("20.00")   # 2 unidades perdidas en el camino
    assert await _stock(ctx.tenant, ctx.suc, ctx.prod) == 8

    t2 = await TrasladoService.despachar_traslado(
        TrasladoCreate(sucursal_origen_id="CENTRAL", sucursal_destino_id=ctx.suc,
                       items=[TrasladoItemCreate(producto_id=ctx.prod, cantidad=5)]),
        ctx.user,
    )
    await TrasladoService.cancelar_traslado(str(t2.id), ctx.user)
    assert await _saldo(ctx.tenant, "1.1.8") == D("0.00")
    assert await _stock(ctx.tenant, "CENTRAL", ctx.prod) == 90  # 100 − 10 − 5 + 5


async def test_recepcion_de_traslado_previo_a_fase3_no_deja_transito_negativo(ctx):
    viejo = TrasladoInventario(
        tenant_id=ctx.tenant, sucursal_origen_id="CENTRAL", sucursal_origen_nombre="Central",
        sucursal_destino_id=ctx.suc, sucursal_destino_nombre="Prado",
        items=[{"producto_id": ctx.prod, "descripcion": "Bombones", "cantidad_enviada": 4,
                "costo_unitario": D("10"), "valor_total": D("40")}],
        valor_total_enviado=D("40"), despachado_por_id="x", despachado_por_nombre="x",
    )
    await viejo.insert()
    await TrasladoService.recibir_traslado(str(viejo.id), TrasladoReceive(items=[]), ctx.user)
    assert await _saldo(ctx.tenant, "1.1.8") == D("0.00")
    assert await _stock(ctx.tenant, ctx.suc, ctx.prod) == 4


async def test_conteo_fisico_aplica_diferencia_al_stock_actual(ctx):
    conteo = ConteoFisico(
        tenant_id=ctx.tenant, sucursal_id="CENTRAL", creado_por="u1",
        items=[ConteoItem(producto_id=ctx.prod, descripcion="Bombones", stock_sistema=100,
                          stock_fisico=96, diferencia=-4, costo_unitario=10.0, valor_diferencia=-40)],
    )
    await conteo.insert()
    # Mientras se contaba se vendieron 5: el stock actual es 95, no 100.
    await Inventario.get_pymongo_collection().update_one(
        {"tenant_id": ctx.tenant, "sucursal_id": "CENTRAL"}, {"$set": {"cantidad": 95}}
    )
    svc = ConteoFisicoService(MongoConteoFisicoRepository())
    await svc.finalizar_conteo(str(conteo.id), ctx.tenant, ctx.user)

    assert await _stock(ctx.tenant, "CENTRAL", ctx.prod) == 91
    assert await _saldo(ctx.tenant, "5.5") == D("40.00")
    with pytest.raises(HTTPException) as e:
        await svc.finalizar_conteo(str(conteo.id), ctx.tenant, ctx.user)
    assert e.value.status_code == 400
    assert await _saldo(ctx.tenant, "5.5") == D("40.00")  # no se duplica


async def test_merma_b2b_contabiliza_y_vincula_kardex(ctx):
    cliente = Cliente(tenant_id=ctx.tenant, nombre="Supermercado Ketal")
    await cliente.insert()
    nota = await B2BService.registrar_merma(
        ctx.tenant, "CENTRAL", str(cliente.id), [MermaInputItem(producto_id=ctx.prod, cantidad=2)], ctx.user
    )
    assert await _saldo(ctx.tenant, "5.5") == D("20.00")
    log = await InventoryLog.find_one({"tenant_id": ctx.tenant, "referencia_id": str(nota.id)})
    assert log is not None and log.cantidad_movida == -2

    # Un producto de otro tenant no se acepta.
    ajeno = Product(tenant_id="otro_tenant", descripcion="X", categoria_id="c")
    await ajeno.insert()
    try:
        with pytest.raises(HTTPException) as e:
            await B2BService.registrar_merma(
                ctx.tenant, "CENTRAL", str(cliente.id), [MermaInputItem(producto_id=str(ajeno.id), cantidad=1)], ctx.user
            )
        assert e.value.status_code == 404
    finally:
        await ajeno.delete()


async def test_usuario_de_sucursal_no_ajusta_otra_sucursal(ctx):
    vendedor = User(id=ObjectId(), username="v", full_name="V", tenant_id=ctx.tenant, role=UserRole.VENDEDOR,
                    is_active=True, hashed_password="pw", sucursal_id=ctx.suc)
    with pytest.raises(HTTPException) as e:
        await InventarioService.ajustar_inventario(
            AjusteInventario(producto_id=ctx.prod, tipo="AJUSTE", cantidad=0), "CENTRAL", vendedor
        )
    assert e.value.status_code == 403
    assert await _stock(ctx.tenant, "CENTRAL", ctx.prod) == 100
    assert await _saldo(ctx.tenant, "5.5") == D("0.00")


async def test_transito_queda_en_cero_con_costos_de_mas_de_dos_decimales(ctx):
    await Product.get_pymongo_collection().update_one(
        {"tenant_id": ctx.tenant}, {"$set": {"costo_producto": Decimal128("0.335")}}
    )
    t = await TrasladoService.despachar_traslado(
        TrasladoCreate(sucursal_origen_id="CENTRAL", sucursal_destino_id=ctx.suc,
                       items=[TrasladoItemCreate(producto_id=ctx.prod, cantidad=3)]),
        ctx.user,
    )
    await TrasladoService.recibir_traslado(
        str(t.id), TrasladoReceive(items=[TrasladoItemReceive(producto_id=ctx.prod, cantidad_recibida=1)]), ctx.user
    )
    assert await _saldo(ctx.tenant, "1.1.8") == D("0.00")
