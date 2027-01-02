"""
Abonos, compras en efectivo y ventas duplicadas contra un MongoDB real.

Necesitan transacciones, es decir, un MongoDB en modo replica set. Si el de pruebas
es standalone, se omiten. Para ejecutarlos:

    docker run -d --rm --name mongo-rs -p 127.0.0.1:27217:27017 mongo:6.0 --replSet rs0
    docker exec mongo-rs mongosh --quiet --eval "rs.initiate()"
    MONGO_URI="mongodb://127.0.0.1:27217/salessystem_test?directConnection=true" pytest tests/test_integridad_dinero.py
"""
import asyncio
import uuid
from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.application.services.caja_service import CajaService
from app.application.services.caja_totales import calcular_totales
from app.application.services.compra_service import CompraService
from app.application.services.credito_service import CreditoService
from app.application.services.sales_service import SalesService
from app.domain.models.caja import CajaMovimiento
from app.domain.models.cliente import Cliente
from app.domain.models.compra import PurchaseReception, PurchaseReceptionItem
from app.domain.models.credito import CuentaCredito, Deuda, TransaccionCredito
from app.domain.models.inventario import Inventario
from app.domain.models.product import Product
from app.domain.models.sale import Sale
from app.domain.models.user import UserRole
from app.domain.schemas.caja import AbrirCajaIn
from app.domain.schemas.sale import SaleCreate
from app.infrastructure import db as infra_db
from app.infrastructure.indices_criticos import asegurar_indice_ventas_unicas
from app.schemas.credito import AbonoRequestIn

D = Decimal


@pytest.fixture(autouse=True)
async def _requiere_transacciones():
    try:
        hello = await infra_db.get_client().admin.command("hello")
    except Exception:
        pytest.skip("Sin MongoDB de pruebas")
    if "setName" not in hello:
        pytest.skip("MongoDB standalone: no admite transacciones")


def _usuario(tenant, rol=UserRole.ADMIN_MATRIZ, sucursal="S1"):
    return SimpleNamespace(id=uuid.uuid4().hex, role=rol, tenant_id=tenant, sucursal_id=sucursal,
                           full_name="Ana", username="ana")


@pytest.fixture
async def tienda():
    t = f"t-{uuid.uuid4().hex}"
    user = _usuario(t)
    caja = await CajaService.abrir_caja(AbrirCajaIn(monto_inicial=100), user)
    prod = Product(tenant_id=t, descripcion="Choco", categoria_id="c", precio_venta=D("10"), costo_producto=D("4"))
    await prod.insert()
    await Inventario(tenant_id=t, sucursal_id="S1", producto_id=str(prod.id), cantidad=100).insert()
    cli = Cliente(tenant_id=t, nombre="Cliente")
    await cli.insert()
    return SimpleNamespace(t=t, user=user, caja=caja, prod=prod, cli=cli)


def _venta(x, metodo="EFECTIVO", n=10, **kw):
    return SaleCreate(sucursal_id="S1", items=[{"producto_id": str(x.prod.id), "cantidad": n}],
                      pagos=[{"metodo": metodo, "monto": n * 10}], **kw)


def _abono(monto, metodo="EFECTIVO"):
    return AbonoRequestIn(pagos=[{"metodo": metodo, "monto": monto}])


async def _vender_a_credito(x):
    sale = await SalesService.create_sale(_venta(x, "CREDITO", cliente_id=str(x.cli.id)), x.user)
    return sale, await CuentaCredito.find_one({"tenant_id": x.t})


async def _saldos(x):
    cuenta = await CuentaCredito.find_one({"tenant_id": x.t})
    deudas = await Deuda.find({"tenant_id": x.t}).to_list()
    return D(str(cuenta.saldo_total)), sum((D(str(d.saldo_pendiente)) for d in deudas), D("0"))


async def _esperado(caja):
    movs = await CajaMovimiento.find({"sesion_id": str(caja.id)}).to_list()
    return calcular_totales(movs, caja.monto_inicial)


async def _stock(x):
    return (await Inventario.find_one({"tenant_id": x.t})).cantidad


# ── Abonos ───────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("metodo", ["EFECTIVO", "QR", "TARJETA", "TRANSFERENCIA"])
async def test_anular_abono_restaura_deuda_y_caja_una_sola_vez(tienda, metodo):
    sale, cuenta = await _vender_a_credito(tienda)
    await CreditoService.registrar_abono(str(cuenta.id), _abono(40, metodo), tienda.user)
    assert await _saldos(tienda) == (D("60"), D("60"))
    assert (await Sale.get(sale.id)).estado_pago == "PARCIAL"
    abono = await TransaccionCredito.find_one({"tenant_id": tienda.t, "tipo": "ABONO"})

    await CreditoService.anular_abono(str(abono.id), tienda.user)
    with pytest.raises(HTTPException) as exc:
        await CreditoService.anular_abono(str(abono.id), tienda.user)

    assert exc.value.status_code == 400
    assert await _saldos(tienda) == (D("100"), D("100"))
    assert (await TransaccionCredito.get(abono.id)).anulada is True
    assert (await Sale.get(sale.id)).estado_pago == "PENDIENTE"
    totales = await _esperado(tienda.caja)
    assert totales.saldo_calculado == D("100")  # solo el fondo inicial
    assert totales.total_qr == totales.total_tarjeta == D("0")


async def test_abonos_simultaneos_no_se_pisan(tienda):
    _, cuenta = await _vender_a_credito(tienda)
    r = await asyncio.gather(
        *[CreditoService.registrar_abono(str(cuenta.id), _abono(60), tienda.user) for _ in range(2)],
        return_exceptions=True,
    )
    assert sorted(isinstance(x, HTTPException) for x in r) == [False, True]
    assert await _saldos(tienda) == (D("40"), D("40"))
    assert (await _esperado(tienda.caja)).ingresos_efectivo == D("60")


async def test_abono_que_falla_a_mitad_no_deja_rastro(tienda, monkeypatch):
    _, cuenta = await _vender_a_credito(tienda)

    async def _falla(*_, **__):
        raise RuntimeError("corte")

    monkeypatch.setattr(TransaccionCredito, "insert", _falla)
    with pytest.raises(HTTPException):
        await CreditoService.registrar_abono(str(cuenta.id), _abono(40), tienda.user)
    assert await _saldos(tienda) == (D("100"), D("100"))
    assert (await _esperado(tienda.caja)).ingresos_efectivo == D("0")


async def test_abono_no_baja_la_cuenta_mas_que_sus_deudas(tienda):
    """Una cuenta inflada por el error anterior no puede cobrarse por encima de sus deudas."""
    _, cuenta = await _vender_a_credito(tienda)
    await cuenta.set({"saldo_total": D("140")})
    with pytest.raises(HTTPException) as exc:
        await CreditoService.registrar_abono(str(cuenta.id), _abono(140), tienda.user)
    assert exc.value.status_code == 400
    assert "40.00" in exc.value.detail
    assert await _saldos(tienda) == (D("140"), D("100"))


async def test_abono_de_otro_tenant_no_existe(tienda):
    _, cuenta = await _vender_a_credito(tienda)
    ajeno = _usuario(f"t-{uuid.uuid4().hex}")
    await CajaService.abrir_caja(AbrirCajaIn(monto_inicial=0), ajeno)
    with pytest.raises(HTTPException) as exc:
        await CreditoService.registrar_abono(str(cuenta.id), _abono(10), ajeno)
    assert exc.value.status_code == 404


# ── Arqueo: compras pagadas en efectivo ──────────────────────────────────────

async def _comprar(x, user, metodo="CONTADO_EFECTIVO", **kw):
    item = PurchaseReceptionItem(producto_id=str(x.prod.id), nombre_producto="Choco", codigo_producto="C",
                                 cantidad_recibida=5, costo_unitario_real=D("4"), subtotal=D("20"))
    recepcion = PurchaseReception(tenant_id=x.t, sucursal_id="S1", proveedor_id="p", proveedor_nombre="Prov",
                                  numero_documento="F1", detalles=[item], total_real=D("20"),
                                  metodo_pago=metodo, creado_por="")
    return await CompraService().confirm_purchase_reception(recepcion, str(user.id), user.full_name, **kw)


@pytest.mark.parametrize("metodo,esperado", [
    ("CONTADO_EFECTIVO", "80"), ("CONTADO_QR", "100"), ("CONTADO_BANCO", "100"), ("CREDITO", "100"),
])
async def test_solo_la_compra_en_efectivo_sale_de_caja(tienda, metodo, esperado):
    await _comprar(tienda, tienda.user, metodo)
    assert (await _esperado(tienda.caja)).saldo_calculado == D(esperado)


async def test_compra_sale_de_la_caja_de_quien_la_registra(tienda):
    otra = _usuario(tienda.t)
    caja_otra = await CajaService.abrir_caja(AbrirCajaIn(monto_inicial=100), otra)
    await _comprar(tienda, otra)
    assert (await _esperado(caja_otra)).saldo_calculado == D("80")
    assert (await _esperado(tienda.caja)).saldo_calculado == D("100")

    await _comprar(tienda, _usuario(tienda.t))  # sin caja propia y con dos abiertas: no se adivina
    assert (await _esperado(caja_otra)).saldo_calculado == D("80")
    assert (await _esperado(tienda.caja)).saldo_calculado == D("100")


async def test_ingreso_historico_no_toca_la_caja_de_hoy(tienda):
    await _comprar(tienda, tienda.user, afecta_caja=False)
    assert (await _esperado(tienda.caja)).saldo_calculado == D("100")


# ── Ventas duplicadas ────────────────────────────────────────────────────────

@pytest.mark.parametrize("unidades,queda", [(10, 90), (100, 0)])
async def test_envios_simultaneos_crean_una_sola_venta(tienda, unidades, queda):
    """Con 100 unidades, el segundo envío ya no encuentra stock: igual recibe la venta original."""
    r = await asyncio.gather(
        *[SalesService.create_sale(_venta(tienda, n=unidades, idempotency_key="K"), tienda.user) for _ in range(3)]
    )
    assert len({str(s.id) for s in r}) == 1
    assert await Sale.find({"tenant_id": tienda.t}).count() == 1
    assert await _stock(tienda) == queda
    assert (await _esperado(tienda.caja)).saldo_calculado == D(100 + unidades * 10)


async def test_el_arranque_crea_el_indice_unico():
    indices = await Sale.get_pymongo_collection().index_information()
    unico = next(i for i in indices.values() if i.get("unique"))
    assert [k for k, _ in unico["key"]] == ["tenant_id", "idempotency_key"]


async def test_indice_informa_si_ya_hay_duplicados():
    col = infra_db.get_client()["salessystem_test"][f"sales_{uuid.uuid4().hex}"]
    try:
        doc = {"tenant_id": "t", "idempotency_key": "K"}
        await col.insert_many([dict(doc), dict(doc)])
        assert await asegurar_indice_ventas_unicas(col) is False
        assert await col.count_documents({}) == 2  # no borra nada
        await col.update_many({}, [{"$set": {"idempotency_key": {"$toString": "$_id"}}}])
        assert await asegurar_indice_ventas_unicas(col) is True
        assert await asegurar_indice_ventas_unicas(col) is True  # repetirlo no falla
    finally:
        await col.drop()
