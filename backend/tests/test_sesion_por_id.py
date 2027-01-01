"""La sesión se identifica por ID y el username es único en todas las empresas. Requiere MongoDB."""
import hashlib
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
import pytest
import pytest_asyncio
from fastapi import HTTPException

import tests.conftest as tc
from app.api.v1.endpoints.auth import impersonate_user
from app.api.v1.endpoints.saas_staff import SaasStaffCreate, create_saas_staff
from app.application.services.account_activation_service import AccountActivationService
from app.domain.models.account_token import AccountToken
from app.domain.models.tenant import Tenant
from app.domain.models.user import User, UserRole
from app.infrastructure.auth import (
    ALGORITHM,
    SECRET_KEY,
    create_access_token,
    get_current_user,
)
from app.infrastructure.repositories.catalogo_repository import (
    MongoCatalogoAuthRepository,
)
from app.infrastructure.usernames import username_taken

CLAVE = "Clave-Segura-1!"


@pytest_asyncio.fixture(autouse=True)
async def limpiar():
    if not tc.MONGODB_AVAILABLE:
        pytest.skip("MongoDB no disponible")
    yield
    patron = {"$regex": "^ses_", "$options": "i"}
    await User.find({"username": patron}).delete()
    await AccountToken.find({"email": patron}).delete()
    await Tenant.find({"name": patron}).delete()


def _nombre() -> str:
    return f"ses_{uuid4().hex[:10]}"


async def _crear(username: str, role: UserRole, tenant_id: str | None = None, **extra) -> User:
    user = User(username=username, hashed_password="x", role=role, tenant_id=tenant_id, **extra)
    await user.insert()
    return user


async def _registrar(email: str) -> dict:
    """Registro público completo, desde el enlace recibido por correo."""
    raw = uuid4().hex
    await AccountToken(
        email=email,
        token_hash=hashlib.sha256(raw.encode()).hexdigest(),
        expires_at=datetime.now(UTC) + timedelta(hours=1),
        metadata={"business_name": f"ses_{uuid4().hex[:10]}", "full_name": "Test"},
    ).insert()
    return await AccountActivationService.complete_activation(raw, CLAVE, CLAVE)


@pytest.mark.parametrize("mayusculas", [False, True])
async def test_registro_con_username_ocupado_abre_su_propia_cuenta(mayusculas):
    nombre = _nombre()
    jefe = await _crear(nombre.upper() if mayusculas else nombre, UserRole.SUPERADMIN)

    res = await _registrar(f"{nombre}@example.com")

    sesion = await get_current_user(res["access_token"])
    assert sesion.id != jefe.id
    assert sesion.role == UserRole.ADMIN_MATRIZ
    assert sesion.email == f"{nombre}@example.com"
    assert res["username"].startswith(f"{nombre}_")


async def test_registro_publico_conserva_username_libre():
    nombre = _nombre()
    res = await _registrar(f"{nombre}@example.com")
    assert res["username"] == nombre


async def test_usernames_duplicados_antiguos_abren_cada_uno_su_cuenta():
    nombre = _nombre()
    usuarios = [
        await _crear(nombre, UserRole.SUPERADMIN),
        await _crear(nombre, UserRole.CAJERO, "t1"),
        await _crear(nombre, UserRole.CAJERO, "t2"),
    ]
    for user in usuarios:
        token = create_access_token({"sub": str(user.id)})
        assert (await get_current_user(token)).id == user.id


async def test_token_con_username_o_id_inexistente_se_rechaza():
    nombre = _nombre()
    await _crear(nombre, UserRole.SUPERADMIN)
    for datos in ({"sub": nombre}, {"sub": "f" * 24}, {}):
        with pytest.raises(HTTPException) as exc:
            await get_current_user(create_access_token(datos))
        assert exc.value.status_code == 401


async def test_suplantar_usuario_emite_su_id():
    jefe = await _crear(_nombre(), UserRole.SUPERADMIN)
    cajero = await _crear(_nombre(), UserRole.CAJERO, "t1")
    res = await impersonate_user(str(cajero.id), current_user=jefe)
    payload = jwt.decode(res["access_token"], SECRET_KEY, algorithms=[ALGORITHM])
    assert payload["sub"] == str(cajero.id)


async def test_catalogo_no_repite_username_de_cuenta_desactivada():
    email = f"{_nombre()}@example.com"
    await _crear(email, UserRole.CATALOGO_MERCHANT, "t1", email=email, is_active=False)
    nuevo = await MongoCatalogoAuthRepository().create_user(
        {"username": email, "email": email, "hashed_password": "x", "tenant_id": "t2"}
    )
    assert nuevo["username"].startswith(f"{email}_")


async def test_colaborador_no_repite_username_con_mayusculas():
    nombre = _nombre()
    await _crear(nombre, UserRole.CAJERO, "t1")
    datos = SaasStaffCreate(
        username=nombre.upper(), email=f"{nombre}@example.com", password=CLAVE, full_name="X"
    )
    with pytest.raises(HTTPException) as exc:
        await create_saas_staff(datos, current_user=None)
    assert exc.value.status_code == 400


async def test_username_taken_excluye_la_propia_cuenta():
    user = await _crear(_nombre(), UserRole.ADMIN_MATRIZ, "t1")
    assert await username_taken(user.username.upper())
    assert not await username_taken(user.username, exclude_id=user.id)
