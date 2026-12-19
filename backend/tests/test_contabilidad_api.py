"""Endpoints /api/v1/contabilidad: acceso, asiento manual, reversa, saldos, config, integridad."""
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from bson import ObjectId
from httpx import ASGITransport, AsyncClient

from app.domain.models.contabilidad import (
    AsientoContable,
    ConfigContable,
    CuentaContable,
    MayorMovimiento,
    SecuenciaContable,
)
from app.domain.models.user import User
from app.infrastructure.auth import get_current_active_user
from app.main import app

BASE = "/api/v1/contabilidad"


@pytest.fixture(autouse=True)
async def require_replica_set():
    import tests.conftest as tc

    if not tc.MONGODB_AVAILABLE:
        pytest.skip("MongoDB no disponible en este entorno")
    from app.infrastructure.db import get_client

    if not (await get_client().admin.command("hello")).get("setName"):
        pytest.skip("El asiento manual usa transacciones: requiere replica set")


@pytest.fixture
async def ctx():
    tenant = f"tenant_api_{uuid.uuid4().hex[:8]}"

    def _user(role: str) -> User:
        return User(id=ObjectId(), username=f"u_{role.lower()}", full_name=f"Usuario {role}",
                    tenant_id=tenant, role=role, is_active=True, hashed_password="pw")

    yield tenant, _user
    app.dependency_overrides.pop(get_current_active_user, None)
    for model in (AsientoContable, MayorMovimiento, SecuenciaContable, ConfigContable, CuentaContable):
        await model.get_pymongo_collection().delete_many({"tenant_id": tenant})


def _asiento(monto="100.00", haber_monto=None):
    return {
        "fecha": datetime.now(UTC).isoformat(),
        "descripcion": "Aporte de capital inicial",
        "lineas": [
            {"cuenta_codigo": "1.1.4", "debe": monto},
            {"cuenta_codigo": "3.1", "haber": haber_monto or monto},
        ],
    }


async def test_cajero_no_accede_a_contabilidad(ctx):
    _, user = ctx
    app.dependency_overrides[get_current_active_user] = lambda: user("CAJERO")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        for url in ("/plan-cuentas", "/asientos", "/configuracion", "/saldos"):
            assert (await ac.get(BASE + url)).status_code == 403
        assert (await ac.post(BASE + "/asientos", json=_asiento())).status_code == 403


async def test_flujo_contador(ctx):
    _, user = ctx
    app.dependency_overrides[get_current_active_user] = lambda: user("ADMIN_MATRIZ")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        plan = (await ac.get(BASE + "/plan-cuentas")).json()
        assert {"1.1.1", "4.1", "5.1"} <= {c["codigo"] for c in plan}

        r = await ac.post(BASE + "/asientos", json=_asiento())
        assert r.status_code == 201, r.text
        asiento = r.json()
        assert asiento["codigo"].startswith("GRL-") and asiento["estado"] == "PUBLICADO"

        descuadrado = await ac.post(BASE + "/asientos", json=_asiento("100", "90"))
        assert descuadrado.status_code == 422 and "descuadrado" in descuadrado.json()["detail"]

        saldos = {s["codigo"]: s for s in (await ac.get(BASE + "/saldos")).json()}
        assert saldos["1.1.4"]["saldo"] == 100.0
        assert saldos["1.1"]["saldo"] == 100.0  # la cuenta de grupo suma a sus hijas
        assert saldos["3.1"]["saldo"] == 100.0  # acreedora: saldo positivo

        rev = await ac.post(f"{BASE}/asientos/{asiento['id']}/revertir", json={"motivo": "Registro duplicado"})
        assert rev.status_code == 201 and rev.json()["reversa_de_id"] == asiento["id"]
        original = (await ac.get(f"{BASE}/asientos/{asiento['id']}")).json()
        assert original["estado"] == "REVERTIDO" and original["anulado"] is True

        integridad = (await ac.get(BASE + "/integridad", params={"gestion": asiento["gestion"]})).json()
        assert integridad == [{"diario": "GENERAL", "ok": True, "asientos": 2, "error": None, "numero": None}]

        ayer = (datetime.now(UTC) - timedelta(days=1)).isoformat()
        cfg = await ac.put(BASE + "/configuracion", json={"fecha_bloqueo": ayer})
        assert cfg.status_code == 200 and cfg.json()["fecha_bloqueo"]
        assert cfg.json()["historial"][0]["tipo"] == "BLOQUEO"
        bloqueado = await ac.post(BASE + "/asientos", json={**_asiento(), "fecha": "2020-01-01T12:00:00Z"})
        assert bloqueado.status_code == 422 and "cerrado" in bloqueado.json()["detail"]

        # El admin de la empresa no puede reabrir: solo el superadministrador, con motivo.
        reabrir = await ac.put(BASE + "/configuracion", json={"quitar_bloqueo": True, "motivo": "Corrección"})
        assert reabrir.status_code == 403


async def test_no_se_ve_ni_revierte_asiento_de_otro_tenant(ctx):
    _, user = ctx
    app.dependency_overrides[get_current_active_user] = lambda: user("ADMIN_MATRIZ")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        asiento = (await ac.post(BASE + "/asientos", json=_asiento())).json()

        intruso = User(id=ObjectId(), username="intruso", tenant_id="tenant_ajeno_api",
                       role="ADMIN_MATRIZ", is_active=True, hashed_password="pw")
        app.dependency_overrides[get_current_active_user] = lambda: intruso
        assert (await ac.get(f"{BASE}/asientos/{asiento['id']}")).status_code == 404
        r = await ac.post(f"{BASE}/asientos/{asiento['id']}/revertir", json={"motivo": "hack"})
        assert r.status_code == 404
    for model in (ConfigContable, CuentaContable, SecuenciaContable):
        await model.get_pymongo_collection().delete_many({"tenant_id": "tenant_ajeno_api"})
