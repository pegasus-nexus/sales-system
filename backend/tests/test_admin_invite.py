"""Invitación de Superadmin: usernames únicos y aviso de correo existente. Requiere MongoDB."""
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
import pytest_asyncio
from fastapi import HTTPException

import tests.conftest as tc
from app.api.v1.endpoints import system_monitor
from app.application.services.system_monitor_service import (
    AdminInviteConflictError,
    SystemMonitorService,
)
from app.domain.models.service_monitor import AdminPasswordSetupToken
from app.domain.models.user import User, UserRole
from app.infrastructure.auth import verify_password


@pytest_asyncio.fixture(autouse=True)
async def limpiar():
    if not tc.MONGODB_AVAILABLE:
        pytest.skip("MongoDB no disponible")
    yield
    await User.find({"username": {"$regex": "^inv_", "$options": "i"}}).delete()
    await AdminPasswordSetupToken.find({"email": {"$regex": "^inv_", "$options": "i"}}).delete()


def _nombre() -> str:
    return f"inv_{uuid4().hex[:10]}"


async def _crear(username: str, email: str, role: UserRole, tenant_id: str | None = None) -> User:
    user = User(username=username, email=email, hashed_password="original", role=role, tenant_id=tenant_id)
    await user.insert()
    return user


def _token(res: dict) -> str:
    return res["setup_url"].split("token=")[1]


async def test_correo_nuevo_crea_superadmin():
    nombre = _nombre()
    service = SystemMonitorService()
    res = await service.generate_admin_setup_token(f"{nombre}@example.com")

    assert res["already_exists"] is False
    await service.complete_admin_setup_password(_token(res), "Clave-Segura-1")
    user = await User.find_one(User.username == nombre)
    assert user.role == UserRole.SUPERADMIN
    assert verify_password("Clave-Segura-1", user.hashed_password)


@pytest.mark.parametrize("mayusculas", [False, True])
async def test_rechaza_username_de_otra_empresa(mayusculas):
    nombre = _nombre()
    existente = nombre.upper() if mayusculas else nombre
    await _crear(existente, f"{nombre}@empresa.com", UserRole.CAJERO, tenant_id="t1")

    with pytest.raises(AdminInviteConflictError, match="nombre de usuario"):
        await SystemMonitorService().generate_admin_setup_token(f"{nombre}@example.com")

    assert await User.find_one({"email": f"{nombre}@example.com"}) is None
    assert await AdminPasswordSetupToken.find_one({"email": f"{nombre}@example.com"}) is None


async def test_rechaza_correo_de_cuenta_no_superadmin():
    nombre = _nombre()
    await _crear(f"{nombre}_x", f"{nombre.upper()}@example.com", UserRole.CAJERO, tenant_id="t1")

    with pytest.raises(AdminInviteConflictError, match="ya está registrado"):
        await SystemMonitorService().generate_admin_setup_token(f"{nombre}@example.com")

    assert await User.find({"email": {"$regex": f"^{nombre}@", "$options": "i"}}).count() == 1


async def test_superadmin_existente_avisa_y_cambia_su_clave():
    nombre = _nombre()
    # Guardado con mayúsculas: el enlace igual debe encontrar la cuenta.
    await _crear(nombre, f"{nombre.upper()}@example.com", UserRole.SUPERADMIN)
    service = SystemMonitorService()

    res = await service.generate_admin_setup_token(f"{nombre}@example.com")

    assert res["already_exists"] is True
    assert "cambiará su contraseña" in res["message"]
    await service.complete_admin_setup_password(_token(res), "Clave-Segura-1")
    user = await User.find_one(User.username == nombre)
    assert verify_password("Clave-Segura-1", user.hashed_password)


async def test_enlace_vencido_no_cambia_la_clave():
    nombre = _nombre()
    service = SystemMonitorService()
    res = await service.generate_admin_setup_token(f"{nombre}@example.com")
    doc = await AdminPasswordSetupToken.find_one({"email": f"{nombre}@example.com"})
    doc.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    await doc.save()

    with pytest.raises(ValueError, match="expirado"):
        await service.complete_admin_setup_password(_token(res), "Clave-Segura-1")


async def test_endpoint_responde_409():
    nombre = _nombre()
    await _crear(nombre, f"{nombre}@empresa.com", UserRole.CAJERO, tenant_id="t1")

    class Req:
        client = None

    with pytest.raises(HTTPException) as exc:
        await system_monitor.invite_admin_setup(
            system_monitor.AdminInviteRequest(email=f"{nombre}@example.com"), Req(), current_user=None
        )
    assert exc.value.status_code == 409
