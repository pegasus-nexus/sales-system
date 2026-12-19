"""Reportes desde el libro mayor contra MongoDB real (requiere replica set)."""
import uuid
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from types import SimpleNamespace as NS

import pytest
from bson import ObjectId
from httpx import ASGITransport, AsyncClient

from app.application.services.contabilidad import reglas
from app.application.services.contabilidad.borrador import (
    AsientoBorrador,
    LineaBorrador,
)
from app.application.services.contabilidad.fabrica import (
    plan_cuentas_service,
    posting_service,
    reportes_contables_service,
)
from app.domain.models.contabilidad import (
    AsientoContable,
    ConfigContable,
    CuentaContable,
    MayorMovimiento,
    SecuenciaContable,
    TipoDiario,
)
from app.domain.models.user import User
from app.infrastructure.auth import get_current_active_user
from app.infrastructure.uow.mongo_uow import MongoUnitOfWork
from app.main import app
from app.utils.date_utils import BOLIVIA_TZ, now_bolivia

D = Decimal
BASE = "/api/v1/contabilidad"


@pytest.fixture(autouse=True)
async def require_replica_set():
    import tests.conftest as tc

    if not tc.MONGODB_AVAILABLE:
        pytest.skip("MongoDB no disponible en este entorno")
    from app.infrastructure.db import get_client

    if not (await get_client().admin.command("hello")).get("setName"):
        pytest.skip("El posting usa transacciones: requiere replica set")


@pytest.fixture
async def tenant():
    t = f"tenant_rep_{uuid.uuid4().hex[:10]}"
    yield t
    app.dependency_overrides.pop(get_current_active_user, None)
    for model in (AsientoContable, MayorMovimiento, SecuenciaContable, ConfigContable, CuentaContable):
        await model.get_pymongo_collection().delete_many({"tenant_id": t})


def _bo(d: date, hh: int, mm: int = 0) -> datetime:
    """Hora local de La Paz (aware)."""
    return datetime.combine(d, time(hh, mm), tzinfo=BOLIVIA_TZ)


async def _publicar(tenant, borrador):
    async with MongoUnitOfWork() as uow:
        return await posting_service().publicar(tenant, borrador, "U1", "Tester", session=uow.session)


def _venta(tenant, total, costo, fecha, sucursal="SUC1"):
    return reglas.asiento_venta(NS(
        id=ObjectId(), tenant_id=tenant, sucursal_id=sucursal, total=D(total),
        pagos=[NS(metodo="EFECTIVO", monto=D(total))],
        items=[NS(costo_unitario=D(costo), cantidad=1)], cliente_id=None, created_at=fecha,
    ))


def _manual(fecha, debe_cod, haber_cod, monto, glosa="Manual"):
    b = AsientoBorrador(diario=TipoDiario.GENERAL, fecha=fecha, descripcion=glosa)
    b.lineas = [LineaBorrador(debe=D(monto), cuenta_codigo=debe_cod), LineaBorrador(haber=D(monto), cuenta_codigo=haber_cod)]
    return b


@pytest.fixture
async def libro(tenant):
    """Tres días atrás: capital 1000; venta 100 (costo 40) a las 23:30 en SUC1.
    Dos días atrás: venta 50 (costo 20) en SUC2 y un gasto de 15 en SUC1."""
    hoy = now_bolivia().date()
    d1, d2 = hoy - timedelta(days=3), hoy - timedelta(days=2)
    await plan_cuentas_service().asegurar_plan(tenant)
    await _publicar(tenant, _manual(_bo(d1, 9), "1.1.4", "3.1", "1000.00", "Aporte de capital"))
    await _publicar(tenant, _venta(tenant, "100.00", "40.00", _bo(d1, 23, 30)))  # 03:30 UTC del día siguiente
    await _publicar(tenant, _venta(tenant, "50.00", "20.00", _bo(d2, 10), sucursal="SUC2"))
    gasto = _manual(_bo(d2, 12), "5.2", "1.1.1", "15.00", "Gasto de limpieza")
    gasto.sucursal_id = "SUC1"
    for ln in gasto.lineas:
        ln.sucursal_id = "SUC1"
    await _publicar(tenant, gasto)
    return {"d1": d1, "d2": d2}


async def test_sumas_y_saldos_respeta_el_dia_boliviano(tenant, libro):
    svc = reportes_contables_service()
    dia1 = await svc.sumas_y_saldos(tenant, libro["d1"], libro["d1"])
    # La venta de las 23:30 en La Paz es del día 1 aunque en UTC ya sea el día 2.
    ventas = next(f for f in dia1.filas if f.codigo == "4.1")
    assert ventas.haber == D("100.00")
    assert dia1.cuadra

    todo = await svc.sumas_y_saldos(tenant, None, None)
    assert todo.cuadra and todo.total_debe == D("1225.00")


async def test_estado_resultados_y_filtro_por_sucursal(tenant, libro):
    svc = reportes_contables_service()
    r = await svc.estado_resultados(tenant, libro["d1"], libro["d2"])
    assert (r.ingresos.total, r.costos.total, r.gastos.total) == (D("150.00"), D("60.00"), D("15.00"))
    assert r.resultado == D("75.00")

    suc2 = await svc.estado_resultados(tenant, libro["d1"], libro["d2"], sucursal_id="SUC2")
    assert (suc2.ingresos.total, suc2.costos.total, suc2.gastos.total) == (D("50.00"), D("20.00"), D("0.00"))


async def test_balance_general_cuadra_desde_el_mayor(tenant, libro):
    b = await reportes_contables_service().balance_general(tenant, libro["d2"])
    assert b.activo.total == D("1075.00")      # 1000 banco + 150 −15 caja − 60 inventario
    assert b.patrimonio.total == D("1000.00")
    assert b.resultado_gestion + b.resultados_anteriores == D("75.00")
    assert b.diferencia == D("0.00")

    al_dia1 = await reportes_contables_service().balance_general(tenant, libro["d1"])
    assert al_dia1.activo.total == D("1060.00") and al_dia1.diferencia == D("0.00")


async def test_libro_mayor_saldo_inicial_arrastre_entre_paginas_y_grupo(tenant, libro):
    svc = reportes_contables_service()
    cuentas = {c.codigo: c for c in await CuentaContable.find({"tenant_id": tenant}).to_list()}
    caja = str(cuentas["1.1.1"].id)

    completo = await svc.libro_mayor(tenant, caja, None, None, limit=100)
    assert [str(m["saldo"]) for m in completo["movimientos"]] == ["100.00", "150.00", "135.00"]
    assert completo["saldo_final"] == D("135.00")

    pag2 = await svc.libro_mayor(tenant, caja, None, None, page=2, limit=1)
    assert pag2["pages"] == 3 and pag2["movimientos"][0]["saldo"] == D("150.00")

    desde_d2 = await svc.libro_mayor(tenant, caja, libro["d2"], None)
    assert desde_d2["saldo_inicial"] == D("100.00")
    assert desde_d2["total_debe"] == D("50.00") and desde_d2["total_haber"] == D("15.00")
    assert desde_d2["saldo_final"] == D("135.00")

    # Cuenta de grupo "1.1" (Activo corriente) incluye caja, inventario y bancos.
    grupo = await svc.libro_mayor(tenant, str(cuentas["1.1"].id), None, None)
    assert grupo["saldo_final"] == D("1075.00")
    # Drill-down: cada movimiento apunta a su asiento y documento de origen.
    venta = next(m for m in grupo["movimientos"] if m["referencia_tipo"] == "VENTA")
    assert venta["asiento_id"] and venta["referencia_id"]


async def test_api_mayor_acceso_y_aislamiento(tenant, libro):
    def _user(role, t=tenant):
        return User(id=ObjectId(), username=f"u_{role.lower()}", full_name=role, tenant_id=t,
                    role=role, is_active=True, hashed_password="pw")

    caja = await CuentaContable.find_one({"tenant_id": tenant, "codigo": "1.1.1"})
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        app.dependency_overrides[get_current_active_user] = lambda: _user("CAJERO")
        assert (await ac.get(BASE + "/mayor/sumas-y-saldos")).status_code == 403

        app.dependency_overrides[get_current_active_user] = lambda: _user("ADMIN_MATRIZ")
        r = await ac.get(BASE + "/mayor/sumas-y-saldos", params={"desde": str(libro["d1"]), "hasta": str(libro["d2"])})
        assert r.status_code == 200 and r.json()["cuadra"] is True
        r = await ac.get(BASE + "/mayor/balance-general", params={"corte": str(libro["d2"])})
        assert r.status_code == 200 and r.json()["diferencia"] == 0
        r = await ac.get(BASE + f"/mayor/cuentas/{caja.id}", params={"limit": 2})
        assert r.status_code == 200 and r.json()["pages"] == 2
        bad = await ac.get(BASE + "/mayor/estado-resultados", params={"desde": "2026-12-10", "hasta": "2026-12-01"})
        assert bad.status_code == 422

        # Otro tenant no ve la cuenta ni sus movimientos.
        app.dependency_overrides[get_current_active_user] = lambda: _user("ADMIN_MATRIZ", t=f"{tenant}_otro")
        assert (await ac.get(BASE + f"/mayor/cuentas/{caja.id}")).status_code == 404
        vacio = (await ac.get(BASE + "/mayor/sumas-y-saldos")).json()
        assert vacio["filas"] == []
