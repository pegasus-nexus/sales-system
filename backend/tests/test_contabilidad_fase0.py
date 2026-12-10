"""Tests de regresión Fase 0 (hotfixes contabilidad). Sin MongoDB: todo con mocks."""
import ast
import inspect
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from typing import ClassVar

import pytest
from bson import Decimal128, ObjectId
from fastapi import HTTPException

from app.api.v1.endpoints import contabilidad as endpoint
from app.application.services import (
    caja_totales,
    contabilidad_asientos_service as asientos_svc,
    contabilidad_auto_posting_service as posting,
    contabilidad_reportes_service as reportes,
    credito_service,
)
from app.domain.models.caja import SubtipoMovimiento
from app.domain.models.contabilidad import LineaAsiento
from app.domain.models.sale import EstadoPago, PagoItem, SaleItem
from app.utils.date_utils import parse_fecha_bolivia

D = Decimal


# ─── 1. Fechas en hora de Bolivia ─────────────────────────────────────────────

def test_fecha_dia_inicio_y_fin_la_paz():
    assert parse_fecha_bolivia("2026-12-03") == datetime(2026, 12, 3, 4, 0, tzinfo=UTC)
    fin = parse_fecha_bolivia("2026-12-03", end_of_day=True)
    assert fin == datetime(2026, 12, 4, 3, 59, 59, 999999, tzinfo=UTC)


def test_fecha_iso_naive_se_interpreta_en_la_paz():
    assert parse_fecha_bolivia("2026-12-03T20:30:00") == datetime(2026, 12, 4, 0, 30, tzinfo=UTC)


def test_fecha_iso_aware_respeta_zona():
    assert parse_fecha_bolivia("2026-12-03T00:00:00Z") == datetime(2026, 12, 3, 0, 0, tzinfo=UTC)
    assert parse_fecha_bolivia("2026-12-03T10:00:00+02:00") == datetime(2026, 12, 3, 8, 0, tzinfo=UTC)
    # end_of_day no altera un datetime completo
    assert parse_fecha_bolivia("2026-12-03T00:00:00Z", end_of_day=True).hour == 0


@pytest.mark.parametrize("valor", ["", "hoy", "2026-13-01", "2026-02-30", "03/12/2026", "2026-12-03T25:00"])
def test_fecha_invalida_lanza_value_error(valor):
    with pytest.raises(ValueError):
        parse_fecha_bolivia(valor)


def test_endpoint_fecha_invalida_da_422():
    with pytest.raises(HTTPException) as exc:
        endpoint._fecha_param("fecha_inicio", "no-es-fecha", end_of_day=False)
    assert exc.value.status_code == 422
    assert "fecha_inicio" in exc.value.detail


def test_endpoint_rango_un_dia_cubre_dia_completo_la_paz():
    inicio, fin = endpoint._rango("2026-12-03", "2026-12-03")
    assert fin - inicio == timedelta(hours=23, minutes=59, seconds=59, microseconds=999999)
    # Una venta a las 22:00 La Paz (02:00 UTC del día siguiente) entra en el rango
    venta = datetime(2026, 12, 4, 2, 0, tzinfo=UTC)
    assert inicio <= venta <= fin


def test_endpoint_rango_invertido_da_422():
    with pytest.raises(HTTPException) as exc:
        endpoint._rango("2026-12-05", "2026-12-01")
    assert exc.value.status_code == 422


# ─── 2. post_sale: crédito / caja / vuelto ────────────────────────────────────

def _cuenta(codigo):
    return SimpleNamespace(id=f"id_{codigo}", codigo=codigo, nombre=f"Cuenta {codigo}")


class _FakeAsiento:
    insertados: ClassVar[list] = []

    def __init__(self, **kw):
        self.__dict__.update(kw)

    async def insert(self, session=None):
        _FakeAsiento.insertados.append(self)
        return self


@pytest.fixture
def posting_env(monkeypatch):
    cuentas = {c: _cuenta(c) for c in ("1.1.1", "1.1.2", "1.1.3", "4.1", "5.1")}
    saldos = []
    _FakeAsiento.insertados = []

    async def fake_get(tenant_id, codigo, session=None):
        return cuentas.get(codigo)

    async def fake_numero(tenant_id, session=None):
        return 1

    async def fake_balance(cuenta, delta_debe, delta_haber, session=None):
        saldos.append((cuenta.codigo, delta_debe, delta_haber))

    svc = posting.ContabilidadAutoPostingService
    monkeypatch.setattr(svc, "_get_or_seed_account", staticmethod(fake_get))
    monkeypatch.setattr(svc, "_get_next_asiento_numero", staticmethod(fake_numero))
    monkeypatch.setattr(svc, "_update_account_balance", staticmethod(fake_balance))
    monkeypatch.setattr(posting, "AsientoContable", _FakeAsiento)
    return SimpleNamespace(cuentas=cuentas, saldos=saldos, svc=svc)


def _venta(total, pagos, estado=EstadoPago.PAGADO, costo="4", cantidad=2):
    return SimpleNamespace(
        id=ObjectId(), tenant_id="t1", total=D(total), estado_pago=estado,
        created_at=datetime.now(UTC),
        pagos=[PagoItem(metodo=m, monto=D(v)) for m, v in pagos],
        items=[SaleItem(producto_id="p1", cantidad=cantidad, costo_unitario=D(costo))],
    )


def _por_cuenta(asiento):
    out = {}
    for linea in asiento.lineas:
        d, h = out.get(linea.cuenta_codigo, (D("0"), D("0")))
        out[linea.cuenta_codigo] = (d + D(str(linea.debe)), h + D(str(linea.haber)))
    return out


def _assert_cuadra(asiento):
    debe = sum(D(str(linea.debe)) for linea in asiento.lineas)
    haber = sum(D(str(linea.haber)) for linea in asiento.lineas)
    assert debe == haber
    assert D(str(asiento.total_debe)) == D(str(asiento.total_haber)) == debe


async def test_post_sale_contado(posting_env):
    a = await posting_env.svc.post_sale(_venta("100", [("QR", "100")]), "u")
    _assert_cuadra(a)
    c = _por_cuenta(a)
    assert c["1.1.1"] == (D("100"), D("0"))
    assert "1.1.2" not in c
    assert c["4.1"] == (D("0"), D("100"))
    assert c["5.1"] == (D("8"), D("0")) and c["1.1.3"] == (D("0"), D("8"))


async def test_post_sale_credito_total(posting_env):
    # create_sale no persiste el pago CREDITO: pagos vacío + estado PENDIENTE
    a = await posting_env.svc.post_sale(_venta("150", [], EstadoPago.PENDIENTE), "u")
    _assert_cuadra(a)
    c = _por_cuenta(a)
    assert "1.1.1" not in c
    assert c["1.1.2"] == (D("150"), D("0"))
    assert c["4.1"] == (D("0"), D("150"))


async def test_post_sale_mixto(posting_env):
    a = await posting_env.svc.post_sale(_venta("150", [("EFECTIVO", "50")], EstadoPago.PARCIAL), "u")
    _assert_cuadra(a)
    c = _por_cuenta(a)
    assert c["1.1.1"] == (D("50"), D("0"))
    assert c["1.1.2"] == (D("100"), D("0"))


async def test_post_sale_efectivo_con_vuelto_no_excede_total(posting_env):
    # Cliente entrega 200 por una venta de 120: Caja se debita solo 120 (neto del vuelto)
    a = await posting_env.svc.post_sale(_venta("120", [("EFECTIVO", "200")]), "u")
    _assert_cuadra(a)
    assert _por_cuenta(a)["1.1.1"] == (D("120"), D("0"))


async def test_post_sale_monto_credito_explicito(posting_env):
    a = await posting_env.svc.post_sale(_venta("90", [("EFECTIVO", "90")]), "u", monto_credito=D("30"))
    c = _por_cuenta(a)
    assert c["1.1.1"] == (D("60"), D("0")) and c["1.1.2"] == (D("30"), D("0"))
    _assert_cuadra(a)


async def test_post_sale_credito_sin_cuenta_cxc_no_genera_asiento(posting_env):
    del posting_env.cuentas["1.1.2"]
    a = await posting_env.svc.post_sale(_venta("150", [], EstadoPago.PENDIENTE), "u")
    assert a is None
    assert _FakeAsiento.insertados == [] and posting_env.saldos == []


async def test_post_sale_saldos_solo_tras_insertar(posting_env):
    await posting_env.svc.post_sale(_venta("100", [("EFECTIVO", "100")]), "u")
    assert len(_FakeAsiento.insertados) == 1
    assert {s[0] for s in posting_env.saldos} == {"1.1.1", "4.1", "5.1", "1.1.3"}


async def test_publicar_rechaza_asiento_descuadrado(posting_env):
    caja, ventas = posting_env.cuentas["1.1.1"], posting_env.cuentas["4.1"]
    lineas = [
        LineaAsiento(cuenta_id=caja.id, cuenta_codigo="1.1.1", cuenta_nombre="c", debe=D("10")),
        LineaAsiento(cuenta_id=ventas.id, cuenta_codigo="4.1", cuenta_nombre="v", haber=D("9")),
    ]
    asiento = _FakeAsiento(tenant_id="t1", lineas=lineas, referencia_tipo="X", referencia_id="1",
                           total_debe=D("10"), total_haber=D("9"))
    res = await posting_env.svc._publicar(asiento, {caja.id: caja, ventas.id: ventas})
    assert res is None
    assert _FakeAsiento.insertados == [] and posting_env.saldos == []


def test_desglose_nunca_negativo_ni_mayor_al_total():
    v = _venta("100", [], EstadoPago.PAGADO)
    assert posting.calcular_desglose_venta(v, D("500")) == (D("0"), D("100"))
    assert posting.calcular_desglose_venta(v, D("-5")) == (D("100"), D("0"))


# ─── 3. anular_abono: subtipos válidos y arqueo ───────────────────────────────

def test_credito_service_no_usa_subtipos_inexistentes():
    tree = ast.parse(inspect.getsource(credito_service))
    usados = {
        n.attr for n in ast.walk(tree)
        if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == "SubtipoMovimiento"
    }
    assert usados, "se esperaba uso de SubtipoMovimiento"
    for attr in usados:
        assert hasattr(SubtipoMovimiento, attr), f"SubtipoMovimiento.{attr} no existe"


@pytest.mark.parametrize("metodo,esperado", [
    ("EFECTIVO", SubtipoMovimiento.INGRESO_EFECTIVO),
    ("TARJETA", SubtipoMovimiento.INGRESO_TARJETA),
    ("QR", SubtipoMovimiento.INGRESO_QR),
    ("TRANSFERENCIA", SubtipoMovimiento.INGRESO_QR),
])
def test_subtipo_caja_abono(metodo, esperado):
    assert credito_service.subtipo_caja_abono(metodo) == esperado


@pytest.mark.parametrize("metodo", ["EFECTIVO", "QR", "TARJETA"])
def test_anulacion_abono_neta_en_arqueo(metodo):
    st = credito_service.subtipo_caja_abono(metodo)
    movs = [
        SimpleNamespace(subtipo=st, tipo="INGRESO", monto=D("80"), sale_id=None),
        SimpleNamespace(subtipo=st, tipo="EGRESO", monto=D("80"), sale_id=None),  # anulación
    ]
    t = caja_totales.calcular_totales(movs, D("100"))
    assert t.saldo_calculado == D("100")
    assert t.total_qr == D("0") and t.total_tarjeta == D("0") and t.ingresos_efectivo == D("0")


def test_anulacion_abono_efectivo_reduce_saldo_caja():
    st = credito_service.subtipo_caja_abono("EFECTIVO")
    movs = [SimpleNamespace(subtipo=st, tipo="EGRESO", monto=D("30"), sale_id=None)]
    assert caja_totales.calcular_totales(movs, D("100")).saldo_calculado == D("70")


# ─── 4. Reportes: valorización de inventario sin N+1 ni str vs ObjectId ───────

async def test_costos_por_producto_una_consulta_ignora_invalidos(monkeypatch):
    oid = ObjectId()
    llamadas = []

    class _Q:
        def __init__(self, items):
            self.items = items

        async def to_list(self):
            return self.items

    class _FakeProduct:
        @staticmethod
        def find(query):
            llamadas.append(query)
            return _Q([SimpleNamespace(id=oid, costo_producto=D("3.50"))])

    monkeypatch.setattr(reportes, "Product", _FakeProduct)
    costos = await reportes._costos_por_producto("t1", [str(oid), str(oid), "no-valido", None])
    assert len(llamadas) == 1
    assert llamadas[0] == {"_id": {"$in": [oid]}, "tenant_id": "t1"}
    assert costos == {str(oid): D("3.50")}


async def test_costos_por_producto_sin_ids_validos_no_consulta(monkeypatch):
    class _Boom:
        @staticmethod
        def find(query):
            raise AssertionError("no debía consultar")

    monkeypatch.setattr(reportes, "Product", _Boom)
    assert await reportes._costos_por_producto("t1", ["x"]) == {}


# ─── 5. GET /asientos: serialización segura ───────────────────────────────────

def test_serialize_asiento_montos_float_y_forma():
    linea = SimpleNamespace(cuenta_id="c", cuenta_codigo="1.1.1", cuenta_nombre="Caja",
                            debe=D("10.50"), haber=D("0"), descripcion=None)
    a = SimpleNamespace(id=ObjectId(), numero=7, fecha=datetime.now(UTC), descripcion="x", lineas=[linea],
                        total_debe=Decimal128("10.50"), total_haber=D("10.5"), referencia_tipo="VENTA",
                        referencia_id="r", es_automatico=True, anulado=False, creado_por="u",
                        created_at=datetime.now(UTC))
    out = asientos_svc.serialize_asiento(a)
    assert set(out) == {"id", "numero", "fecha", "descripcion", "lineas", "total_debe", "total_haber",
                        "referencia_tipo", "referencia_id", "es_automatico", "anulado", "creado_por", "created_at"}
    assert out["total_debe"] == 10.5 and out["total_haber"] == 10.5
    assert out["lineas"][0]["debe"] == 10.5 and out["lineas"][0]["haber"] == 0.0
    assert isinstance(out["id"], str)


def test_build_query_asientos_filtra_tenant_fechas_y_tipo():
    i, f = datetime(2026, 1, 1, tzinfo=UTC), datetime(2026, 1, 31, tzinfo=UTC)
    q = asientos_svc.ContabilidadAsientosService.build_query("t1", i, f, "VENTA")
    assert q == {"tenant_id": "t1", "fecha": {"$gte": i, "$lte": f}, "referencia_tipo": "VENTA"}
    assert asientos_svc.ContabilidadAsientosService.build_query("t1") == {"tenant_id": "t1"}
