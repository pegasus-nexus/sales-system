"""Fase 3b: pedidos internos, canjes de Momentos Taboada y egresos del fondo (requiere replica set)."""
import asyncio
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace as NS  # noqa: N814

import pytest
from bson import ObjectId
from fastapi import HTTPException

from app.application.services.contabilidad import reglas
from app.application.services.contabilidad.fabrica import reportes_contables_service
from app.application.services.momentos_taboada_logistica_service import MomentosTaboadaLogisticaService
from app.application.services.momentos_taboada_service import MomentosTaboadaService
from app.application.services.pedidos_service import PedidosService
from app.domain.models.cliente import Cliente
from app.domain.models.contabilidad import (
    AsientoContable,
    ConfigContable,
    CuentaContable,
    MayorMovimiento,
    SecuenciaContable,
)
from app.domain.models.inventario import Inventario, InventoryLog
from app.domain.models.momentos_taboada import (
    CanjeMomentosTaboada,
    MovimientoCajaChicaTaboada,
    PremioMomentosTaboada,
)
from app.domain.models.pedido_interno import PedidoInterno
from app.domain.models.product import Product
from app.domain.models.sale import Sale, SaleItem
from app.domain.models.sucursal import Sucursal
from app.domain.models.user import User, UserRole
from app.domain.schemas.pedidos import (
    PedidoCreate,
    PedidoItemCreate,
    PedidoRecepcion,
    PedidoRecepcionItem,
)

D = Decimal


def test_regla_copago_cero_no_genera_asiento():
    canje = NS(id=ObjectId(), created_at=None, premio_nombre="Taza", cliente_nombre="Ana", sucursal_id="S1",
               copago_bs=0.0, metodo_pago="EFECTIVO")
    assert reglas.asiento_copago_canje(canje).lineas == []
    canje.copago_bs = 19.0
    b = reglas.asiento_copago_canje(canje)
    assert [(ln.rol.value, ln.debe, ln.haber) for ln in b.lineas] == [
        ("CAJA_EFECTIVO", D("19.00"), D("0")), ("OTROS_INGRESOS", D("0"), D("19.00"))
    ]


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
    t = f"tenant_ped_{uuid.uuid4().hex[:10]}"
    suc_a = Sucursal(tenant_id=t, nombre="Prado", ciudad="La Paz", direccion="Av. 16 de Julio")
    suc_b = Sucursal(tenant_id=t, nombre="Sopocachi", ciudad="La Paz", direccion="Av. 20 de Octubre")
    await suc_a.insert()
    await suc_b.insert()
    prod = Product(tenant_id=t, descripcion="Bombones 250g", categoria_id="cat",
                   costo_producto=D("10.00"), precio_venta=D("25.00"))
    await prod.insert()
    await Inventario(tenant_id=t, sucursal_id="CENTRAL", producto_id=str(prod.id), cantidad=100).insert()
    await Inventario(tenant_id=t, sucursal_id=str(suc_a.id), producto_id=str(prod.id), cantidad=50).insert()
    user = User(id=ObjectId(), username="admin", full_name="Admin", tenant_id=t, role=UserRole.ADMIN_MATRIZ,
                is_active=True, hashed_password="pw", sucursal_id="CENTRAL")
    yield NS(tenant=t, a=str(suc_a.id), b=str(suc_b.id), prod=str(prod.id), user=user)
    modelos = (AsientoContable, MayorMovimiento, SecuenciaContable, ConfigContable, CuentaContable, Inventario,
               InventoryLog, Product, Sucursal, PedidoInterno, Cliente, Sale, PremioMomentosTaboada,
               CanjeMomentosTaboada, MovimientoCajaChicaTaboada)
    for m in modelos:
        await m.get_pymongo_collection().delete_many({"tenant_id": t})


async def _saldo(tenant, codigo) -> Decimal:
    r = await reportes_contables_service().sumas_y_saldos(tenant, None, None)
    assert r.cuadra
    fila = next((f for f in r.filas if f.codigo == codigo), None)
    return fila.saldo if fila else D("0.00")


async def test_pedido_interno_despacho_y_recepcion_parcial_al_costo(ctx):
    pedido = await PedidosService.crear_pedido(
        PedidoCreate(sucursal_origen_id="CENTRAL", sucursal_destino_id=ctx.a,
                     items=[PedidoItemCreate(producto_id=ctx.prod, cantidad=10)]),
        ctx.user,
    )
    await PedidosService.despachar_pedido(str(pedido.id), ctx.user)
    assert await _saldo(ctx.tenant, "1.1.8") == D("100.00")  # 10 × costo 10, no precio
    await PedidosService.recibir_pedido(
        str(pedido.id), PedidoRecepcion(items=[PedidoRecepcionItem(producto_id=ctx.prod, cantidad_recibida=8)]), ctx.user
    )
    assert await _saldo(ctx.tenant, "1.1.8") == D("0.00")
    assert await _saldo(ctx.tenant, "5.5") == D("20.00")
    assert await _saldo(ctx.tenant, "1.1.3") == D("-20.00")


async def test_transferencia_directa_entre_sucursales_usa_costo_y_cierra_transito(ctx):
    await PedidosService.crear_pedido(
        PedidoCreate(sucursal_origen_id=ctx.a, sucursal_destino_id=ctx.b, transferencia_directa=True,
                     items=[PedidoItemCreate(producto_id=ctx.prod, cantidad=5)]),
        ctx.user,
    )
    asientos = await AsientoContable.find({"tenant_id": ctx.tenant}).to_list()
    assert sorted(a.referencia_tipo for a in asientos) == ["PEDIDO_INTERNO", "PEDIDO_INTERNO_RECEPCION"]
    assert await _saldo(ctx.tenant, "1.1.8") == D("0.00")
    despacho = next(a for a in asientos if a.referencia_tipo == "PEDIDO_INTERNO")
    assert sum(D(str(ln.debe)) for ln in despacho.lineas) == D("50.00")  # costo, no precio público 125


async def _cliente_con_sellos(c, telefono="70000001", total="90.00"):
    cli = Cliente(tenant_id=c.tenant, nombre="Ana", telefono=telefono)
    await cli.insert()
    await Sale(tenant_id=c.tenant, sucursal_id=c.a, items=[SaleItem(producto_id=c.prod)], total=D(total),
               cliente_id=str(cli.id), created_at=datetime(2026, 12, 1, tzinfo=UTC)).insert()
    return cli


async def _premio(c, sellos=3, copago=19.0, stock=5, codigo="TAZA"):
    p = PremioMomentosTaboada(tenant_id=c.tenant, codigo=codigo, nombre=f"Premio {codigo}", descripcion="x",
                              sellos_requeridos=sellos, copago_bs=copago, stock_por_sucursal={c.a: stock})
    await p.insert()
    return p


async def test_canje_contabiliza_copago_y_descuenta_stock(ctx):
    await _cliente_con_sellos(ctx)
    premio = await _premio(ctx)
    res = await MomentosTaboadaService.registrar_canje(
        ctx.tenant, {"premio_id": str(premio.id), "sucursal_id": ctx.a, "cliente_telefono": "70000001",
                     "metodo_pago": "efectivo"}, ctx.user,
    )
    assert res["stock_restante_sucursal"] == 4 and res["sellos_restantes"] == 0
    assert await _saldo(ctx.tenant, "1.1.1") == D("19.00")
    assert abs(await _saldo(ctx.tenant, "4.2")) == D("19.00")

    with pytest.raises(HTTPException) as e:  # ya no le quedan sellos
        await MomentosTaboadaService.registrar_canje(
            ctx.tenant, {"premio_id": str(premio.id), "sucursal_id": ctx.a, "cliente_telefono": "70000001"}, ctx.user
        )
    assert e.value.status_code == 400
    assert await CanjeMomentosTaboada.find({"tenant_id": ctx.tenant}).count() == 1


async def test_dos_canjes_simultaneos_no_gastan_los_mismos_sellos(ctx):
    await _cliente_con_sellos(ctx)
    p1, p2 = await _premio(ctx, codigo="TAZA"), await _premio(ctx, codigo="CORAZON")
    payload = {"sucursal_id": ctx.a, "cliente_telefono": "70000001", "metodo_pago": "QR"}
    resultados = await asyncio.gather(
        MomentosTaboadaService.registrar_canje(ctx.tenant, {**payload, "premio_id": str(p1.id)}, ctx.user),
        MomentosTaboadaService.registrar_canje(ctx.tenant, {**payload, "premio_id": str(p2.id)}, ctx.user),
        return_exceptions=True,
    )
    ok = [r for r in resultados if isinstance(r, dict)]
    errores = [r for r in resultados if isinstance(r, HTTPException)]
    assert len(ok) == 1 and len(errores) == 1 and errores[0].status_code == 400
    assert await CanjeMomentosTaboada.find({"tenant_id": ctx.tenant}).count() == 1
    assert await _saldo(ctx.tenant, "1.1.4") == D("19.00")


async def test_canje_sin_stock_o_metodo_invalido_no_registra_nada(ctx):
    await _cliente_con_sellos(ctx)
    premio = await _premio(ctx, stock=0)
    base = {"premio_id": str(premio.id), "sucursal_id": ctx.a, "cliente_telefono": "70000001"}
    for extra in ({}, {"metodo_pago": "TARJETA"}):
        with pytest.raises(HTTPException) as e:
            await MomentosTaboadaService.registrar_canje(ctx.tenant, {**base, **extra}, ctx.user)
        assert e.value.status_code == 400
    assert await AsientoContable.find({"tenant_id": ctx.tenant}).count() == 0


async def test_egreso_del_fondo_de_promocion_se_contabiliza_como_gasto(ctx):
    egreso = {"tenant_id": ctx.tenant, "sucursal_id": ctx.a, "metodo_pago": "QR", "descripcion": "Empaques",
              "current_user": ctx.user}
    with pytest.raises(HTTPException) as e:  # fondo vacío: no puede quedar negativo
        await MomentosTaboadaLogisticaService.registrar_egreso_caja_chica(monto=30.0, **egreso)
    assert e.value.status_code == 400
    await MovimientoCajaChicaTaboada(tenant_id=ctx.tenant, sucursal_id=ctx.a, sucursal_nombre="Prado",
                                     tipo="INGRESO_CANJE", monto=50.0, descripcion="Copagos").insert()
    await MomentosTaboadaLogisticaService.registrar_egreso_caja_chica(
        tenant_id=ctx.tenant, sucursal_id=ctx.a, monto=30.0, metodo_pago="QR", descripcion="Empaques", current_user=ctx.user
    )
    assert await _saldo(ctx.tenant, "5.2") == D("30.00")
    assert await _saldo(ctx.tenant, "1.1.4") == D("-30.00")
    with pytest.raises(HTTPException):
        await MomentosTaboadaLogisticaService.registrar_egreso_caja_chica(
            tenant_id=ctx.tenant, sucursal_id=ctx.a, monto=float("nan"), metodo_pago="QR", descripcion="x", current_user=ctx.user
        )


async def test_vendedor_no_hace_transferencia_directa_desde_otra_sucursal(ctx):
    vendedor = User(id=ObjectId(), username="v", full_name="V", tenant_id=ctx.tenant, role=UserRole.VENDEDOR,
                    is_active=True, hashed_password="pw", sucursal_id=ctx.b)
    with pytest.raises(HTTPException) as e:
        await PedidosService.crear_pedido(
            PedidoCreate(sucursal_origen_id=ctx.a, sucursal_destino_id=ctx.b, transferencia_directa=True,
                         items=[PedidoItemCreate(producto_id=ctx.prod, cantidad=5)]),
            vendedor,
        )
    assert e.value.status_code == 403
    inv = await Inventario.find_one({"tenant_id": ctx.tenant, "sucursal_id": ctx.a, "producto_id": ctx.prod})
    assert inv.cantidad == 50
    with pytest.raises(HTTPException) as e:  # sucursal inexistente en el tenant
        await PedidosService.crear_pedido(
            PedidoCreate(sucursal_origen_id="CENTRAL", sucursal_destino_id=str(ObjectId()),
                         items=[PedidoItemCreate(producto_id=ctx.prod, cantidad=1)]),
            ctx.user,
        )
    assert e.value.status_code == 404


async def test_canje_exige_identificar_al_cliente_y_guarda_su_telefono_real(ctx):
    cli = await _cliente_con_sellos(ctx, total="180.00")  # 6 sellos
    premio = await _premio(ctx)
    with pytest.raises(HTTPException) as e:  # nombre parcial: podría ser otra persona
        await MomentosTaboadaService.registrar_canje(
            ctx.tenant, {"premio_id": str(premio.id), "sucursal_id": ctx.a, "cliente_telefono": "Ana"}, ctx.user
        )
    assert e.value.status_code == 400
    await MomentosTaboadaService.registrar_canje(
        ctx.tenant, {"premio_id": str(premio.id), "sucursal_id": ctx.a, "cliente_telefono": str(cli.id)}, ctx.user
    )
    canje = await CanjeMomentosTaboada.find_one({"tenant_id": ctx.tenant})
    assert canje.cliente_telefono == "70000001"
    saldo = await MomentosTaboadaService.buscar_cliente_sellos(ctx.tenant, "70000001")
    assert saldo["balance"]["sellos_disponibles"] == 3
