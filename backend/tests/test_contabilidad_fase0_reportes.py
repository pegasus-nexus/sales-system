"""Fase 0 (post-revisión): queries de reportes, anular_abono seguro y límites de fechas. Sin MongoDB."""
from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
from typing import ClassVar

import pytest
from fastapi import HTTPException

from app.api.v1.endpoints import contabilidad as endpoint, creditos as creditos_endpoint
from app.application.services import (
    contabilidad_reportes_service as reportes,
    credito_service,
)
from app.domain.models.caja import SubtipoMovimiento
from app.domain.models.credito import EstadoDeuda
from app.domain.models.sale import EstadoPago, PagoItem, SaleItem
from app.domain.models.user import UserRole
from app.utils.date_utils import parse_fecha_bolivia

D = Decimal
INI, FIN = datetime(2026, 1, 1, tzinfo=UTC), datetime(2026, 1, 31, tzinfo=UTC)


# ─── 1. Reportes: forma de las queries ────────────────────────────────────────

class _Q:
    def __init__(self, items):
        self.items = items

    async def to_list(self):
        return self.items


def _fake_model(nombre, queries, items=()):
    class _M:
        @staticmethod
        def find(query):
            queries.append((nombre, query))
            return _Q(list(items))
    return _M


def _venta(total, pagos, estado=EstadoPago.PAGADO, anulada=False):
    return SimpleNamespace(
        total=D(total), estado_pago=estado, anulada=anulada,
        pagos=[PagoItem(metodo=m, monto=D(v)) for m, v in pagos],
        items=[SaleItem(producto_id="p1", cantidad=1, costo_unitario=D("1"))],
    )


@pytest.fixture
def fake_reportes(monkeypatch):
    queries: list[tuple[str, dict]] = []
    datos = {
        "Sale": [
            _venta("100", [("EFECTIVO", "100")]),                   # contado
            _venta("150", [], EstadoPago.PENDIENTE),                # crédito total
            _venta("200", [("QR", "50")], EstadoPago.PARCIAL),      # mixto: 50 contado
        ],
        "TransaccionCredito": [SimpleNamespace(monto=D("30"))],
        "CajaMovimiento": [SimpleNamespace(monto=D("10"), tipo="EGRESO")],
        "PurchaseReception": [SimpleNamespace(total_real=D("40"))],
    }
    for nombre in ("Sale", "Deuda", "CuentaPorPagar", "CajaMovimiento", "TransaccionCredito",
                   "PurchaseReception", "Inventario", "Product"):
        monkeypatch.setattr(reportes, nombre, _fake_model(nombre, queries, datos.get(nombre, [])))
    return queries


async def _correr_todos(sucursal_id=None):
    svc = reportes.ContabilidadReportesService
    await svc.get_estado_resultados("t1", INI, FIN, sucursal_id)
    await svc.get_balance_general("t1", FIN, sucursal_id)
    return await svc.get_flujo_efectivo("t1", INI, FIN, sucursal_id)


@pytest.mark.parametrize("sucursal_id", [None, "s1"])
async def test_queries_tenant_sucursal_sin_is_active(fake_reportes, sucursal_id):
    # Inventario vacío => Product no se consulta aquí (cubierto en el test siguiente).
    await _correr_todos(sucursal_id)
    modelos = {n for n, _ in fake_reportes}
    assert modelos >= {"Sale", "Deuda", "CuentaPorPagar", "CajaMovimiento", "TransaccionCredito",
                       "PurchaseReception", "Inventario"}
    for nombre, q in fake_reportes:
        assert q.get("tenant_id") == "t1", nombre
        if nombre != "Product":
            assert "is_active" not in q, nombre
            if sucursal_id:
                assert q.get("sucursal_id") == "s1", nombre
            else:
                assert "sucursal_id" not in q, nombre


async def test_queries_product_con_tenant(monkeypatch, fake_reportes):
    from bson import ObjectId
    oid = str(ObjectId())
    monkeypatch.setattr(reportes, "Inventario", _fake_model(
        "Inventario", fake_reportes, [SimpleNamespace(producto_id=oid, cantidad=2)]))
    await reportes.ContabilidadReportesService.get_balance_general("t1", FIN, "s1")
    product_qs = [q for n, q in fake_reportes if n == "Product"]
    assert len(product_qs) == 1 and product_qs[0]["tenant_id"] == "t1"


async def test_estados_excluidos_usan_valores_reales(fake_reportes):
    await _correr_todos()
    deuda = next(q for n, q in fake_reportes if n == "Deuda")
    cxp = next(q for n, q in fake_reportes if n == "CuentaPorPagar")
    assert sorted(deuda["estado"]["$nin"]) == ["ANULADA", "PAGADA"]
    assert sorted(cxp["estado"]["$nin"]) == ["CANCELADO", "PAGADO"]


async def test_gastos_filtran_subtipo_gasto(fake_reportes):
    await _correr_todos()
    gastos = [q for n, q in fake_reportes if n == "CajaMovimiento" and q.get("tipo") == "EGRESO"]
    assert len(gastos) == 2  # estado de resultados + flujo
    for q in gastos:
        assert q["subtipo"] == SubtipoMovimiento.GASTO.value
        assert set(q["fecha"]) == {"$gte", "$lte"}


async def test_flujo_cobros_ventas_excluye_credito(fake_reportes):
    flujo = await _correr_todos()
    op = flujo["operativas"]
    # 100 contado + 0 (crédito total) + 50 (mixto) ; los 150+150 a crédito no entran
    assert op["cobros_ventas"] == 150.0
    assert op["cobros_creditos"] == 30.0
    assert op["gastos_operativos"] == 10.0
    assert op["pagos_proveedores"] == 40.0
    assert op["flujo_neto"] == 150.0 + 30.0 - 10.0 - 40.0


# ─── 2. anular_abono ──────────────────────────────────────────────────────────

class _Doc(SimpleNamespace):
    async def save(self):
        return self


class _FakeMov:
    creados: ClassVar[list] = []

    def __init__(self, **kw):
        self.__dict__.update(kw)

    async def insert(self):
        _FakeMov.creados.append(self)
        return self


class _FakeCajaSesion:
    tenant_id = cajero_id = estado = None
    sesion = None

    @classmethod
    async def find_one(cls, *args, **kwargs):
        return cls.sesion


def _user(role=UserRole.ADMIN_SUCURSAL, sucursal_id="s1"):
    return SimpleNamespace(id="u1", tenant_id="t1", role=role, sucursal_id=sucursal_id,
                           full_name="Admin", username="admin")


@pytest.fixture
def abono_env(monkeypatch):
    tx = _Doc(id="tx1", tenant_id="t1", cuenta_id="c1", sucursal_id="s1", tipo="ABONO", anulada=False,
              monto=D("80"), pagos=[SimpleNamespace(metodo="QR", monto=D("80"))], deudas_afectadas=["d1"],
              anulada_por=None)
    cuenta = _Doc(id="c1abcdef", tenant_id="t1", saldo_total=D("20"), estado_cuenta=None, updated_at=None)
    deuda = _Doc(id="d1", tenant_id="t1", sale_id="v1", monto_original=D("100"), saldo_pendiente=D("20"),
                 estado=EstadoDeuda.PARCIAL, fecha_emision=datetime(2026, 1, 1, tzinfo=UTC), updated_at=None)
    sale = _Doc(id="v1", tenant_id="t1", estado_pago=EstadoPago.PARCIAL)
    _FakeMov.creados = []
    _FakeCajaSesion.sesion = SimpleNamespace(id="caja1", sucursal_id="s1")

    def _getter(obj):
        async def get(_id):
            return obj
        return SimpleNamespace(get=get)

    monkeypatch.setattr(credito_service, "TransaccionCredito", _getter(tx))
    monkeypatch.setattr(credito_service, "CuentaCredito", _getter(cuenta))
    monkeypatch.setattr(credito_service, "Deuda", _getter(deuda))
    monkeypatch.setattr(credito_service, "Sale", _getter(sale))
    monkeypatch.setattr(credito_service, "CajaSesion", _FakeCajaSesion)
    monkeypatch.setattr(credito_service, "CajaMovimiento", _FakeMov)
    return SimpleNamespace(tx=tx, cuenta=cuenta, deuda=deuda, sale=sale)


async def test_anular_abono_cuenta_distinta_404(abono_env):
    with pytest.raises(HTTPException) as exc:
        await credito_service.CreditoService.anular_abono("otra", "tx1", _user())
    assert exc.value.status_code == 404
    assert _FakeMov.creados == [] and abono_env.tx.anulada is False


async def test_anular_abono_otro_tenant_404(abono_env):
    abono_env.tx.tenant_id = "t2"
    with pytest.raises(HTTPException) as exc:
        await credito_service.CreditoService.anular_abono("c1", "tx1", _user())
    assert exc.value.status_code == 404


async def test_anular_abono_otra_sucursal_403(abono_env):
    with pytest.raises(HTTPException) as exc:
        await credito_service.CreditoService.anular_abono("c1", "tx1", _user(sucursal_id="s2"))
    assert exc.value.status_code == 403
    assert _FakeMov.creados == [] and abono_env.tx.anulada is False


async def test_anular_abono_admin_matriz_alcance_global(abono_env):
    await credito_service.CreditoService.anular_abono(
        "c1", "tx1", _user(role=UserRole.ADMIN_MATRIZ, sucursal_id="s2"))
    assert abono_env.tx.anulada is True


async def test_anular_abono_valido_crea_egreso_con_subtipo_ingreso(abono_env):
    cuenta = await credito_service.CreditoService.anular_abono("c1", "tx1", _user())
    assert cuenta is abono_env.cuenta
    assert len(_FakeMov.creados) == 1
    mov = _FakeMov.creados[0]
    assert mov.tipo == "EGRESO" and mov.subtipo == SubtipoMovimiento.INGRESO_QR
    assert D(str(mov.monto)) == D("80") and mov.tenant_id == "t1" and mov.sucursal_id == "s1"
    assert abono_env.tx.anulada is True
    assert D(str(abono_env.deuda.saldo_pendiente)) == D("100")
    assert abono_env.deuda.estado == EstadoDeuda.PENDIENTE
    assert abono_env.sale.estado_pago == EstadoPago.PENDIENTE
    assert D(str(abono_env.cuenta.saldo_total)) == D("100")


async def test_anular_abono_ignora_deuda_y_venta_de_otro_tenant(abono_env):
    abono_env.deuda.tenant_id = "t2"
    await credito_service.CreditoService.anular_abono("c1", "tx1", _user())
    assert D(str(abono_env.deuda.saldo_pendiente)) == D("20")  # no tocada
    assert abono_env.sale.estado_pago == EstadoPago.PARCIAL


async def test_anular_abono_legacy_sin_pagos_asume_efectivo(abono_env):
    abono_env.tx.pagos = []
    await credito_service.CreditoService.anular_abono("c1", "tx1", _user())
    assert _FakeMov.creados[0].subtipo == SubtipoMovimiento.INGRESO_EFECTIVO


def _checker_anular():
    route = next(r for r in creditos_endpoint.router.routes
                 if getattr(r, "path", "").endswith("/transacciones/{transaccion_id}/anular"))
    dep = next(d for d in route.dependant.dependencies if d.name == "current_user")
    return dep.call


@pytest.mark.parametrize("role", [UserRole.CAJERO, UserRole.VENDEDOR, UserRole.SUPERVISOR,
                                  UserRole.FACTURADOR, UserRole.SUPERADMIN_STAFF])
async def test_endpoint_anular_abono_rechaza_roles_no_admin(role):
    with pytest.raises(HTTPException) as exc:
        await _checker_anular()(current_user=SimpleNamespace(role=role))
    assert exc.value.status_code == 403


@pytest.mark.parametrize("role", [UserRole.SUPERADMIN, UserRole.ADMIN_MATRIZ, UserRole.ADMIN_SUCURSAL])
async def test_endpoint_anular_abono_permite_admins(role):
    user = SimpleNamespace(role=role)
    assert await _checker_anular()(current_user=user) is user


# ─── 3. Fechas extremas y rango máximo ────────────────────────────────────────

@pytest.mark.parametrize("valor,eod", [
    ("9999-12-31", False), ("9999-12-31", True), ("0001-01-01T00:00:00+14:00", False),
    ("0001-01-01", False), ("1999-12-31", True), ("2101-01-01", False),
])
def test_fecha_extrema_value_error(valor, eod):
    with pytest.raises(ValueError):
        parse_fecha_bolivia(valor, end_of_day=eod)


def test_fecha_extrema_endpoint_422():
    with pytest.raises(HTTPException) as exc:
        endpoint._fecha_param("fecha_corte", "9999-12-31", end_of_day=True)
    assert exc.value.status_code == 422


def test_fecha_limite_superior_valida():
    assert parse_fecha_bolivia("2100-12-31", end_of_day=True).year == 2101  # 23:59 La Paz -> UTC


def test_rango_mayor_366_dias_422():
    with pytest.raises(HTTPException) as exc:
        endpoint._rango("2025-01-01", "2026-01-03")
    assert exc.value.status_code == 422
    assert exc.value.detail == "El rango máximo es de 366 días"


def test_rango_anio_bisiesto_completo_ok():
    inicio, fin = endpoint._rango("2028-01-01", "2028-12-31")
    assert inicio < fin
