"""
Identidad de usuario entre empresas.

El username y el email solo son únicos dentro de una empresa. Estas pruebas
cubren que dos usuarios homónimos de empresas distintas nunca compartan
sesión: el JWT identifica por ID, el login autentica solo la cuenta cuya
contraseña coincide (ver test_account_security) y la activación genera usernames únicos en la plataforma.
No requieren MongoDB: las consultas a User se simulan.
"""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import jwt
import pytest
from fastapi import HTTPException

import app.application.services.account_activation_service as activation
import app.infrastructure.auth as infra_auth
from app.infrastructure.auth import (
    ALGORITHM,
    SECRET_KEY,
    TOKEN_CLAIMS_VERSION,
    create_access_token,
    create_access_token_for_user,
    get_password_hash,
    resolve_user_from_claims,
)

USER_A_ID = "64b000000000000000000001"
USER_B_ID = "64b000000000000000000002"
TENANT_A = "64a00000000000000000000a"
TENANT_B = "64a00000000000000000000b"


def _user(user_id, tenant_id, password="Clave#123", username="juan"):
    return SimpleNamespace(
        id=user_id,
        username=username,
        email=f"{username}@example.com",
        role="CAJERO",
        tenant_id=tenant_id,
        sucursal_id=None,
        hashed_password=get_password_hash(password),
    )


def _decode(token):
    return jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])


def _fake_user_model(*, get=None, find_one=None, find_results=None):
    model = MagicMock()
    model.get = AsyncMock(return_value=get)
    model.find_one = AsyncMock(return_value=find_one)
    model.find.return_value.limit.return_value.to_list = AsyncMock(
        return_value=find_results or []
    )
    return model


# --- Emisión del token -----------------------------------------------------


def test_token_subject_is_user_id_not_username():
    payload = _decode(create_access_token_for_user(_user(USER_A_ID, TENANT_A)))
    assert payload["sub"] == USER_A_ID
    assert payload["v"] == TOKEN_CLAIMS_VERSION
    assert payload["username"] == "juan"
    assert payload["tenant_id"] == TENANT_A


# --- Resolución del usuario del token --------------------------------------


@pytest.mark.asyncio
async def test_resolve_v2_token_loads_user_by_id(monkeypatch):
    user_a = _user(USER_A_ID, TENANT_A)
    fake = _fake_user_model(get=user_a)
    monkeypatch.setattr(infra_auth, "User", fake)

    payload = _decode(create_access_token_for_user(user_a))
    assert await resolve_user_from_claims(payload) is user_a
    assert str(fake.get.call_args.args[0]) == USER_A_ID
    fake.find_one.assert_not_called()


@pytest.mark.asyncio
async def test_resolve_rejects_token_whose_tenant_differs_from_user(monkeypatch):
    user_b = _user(USER_B_ID, TENANT_B)
    monkeypatch.setattr(infra_auth, "User", _fake_user_model(get=user_b))

    forged = {"sub": USER_B_ID, "v": TOKEN_CLAIMS_VERSION, "tenant_id": TENANT_A}
    assert await resolve_user_from_claims(forged) is None


@pytest.mark.asyncio
async def test_resolve_rejects_v2_token_with_non_objectid_subject(monkeypatch):
    fake = _fake_user_model()
    monkeypatch.setattr(infra_auth, "User", fake)

    payload = {"sub": "juan", "v": TOKEN_CLAIMS_VERSION, "tenant_id": TENANT_A}
    assert await resolve_user_from_claims(payload) is None
    fake.get.assert_not_called()


@pytest.mark.asyncio
async def test_legacy_token_lookup_is_scoped_to_its_tenant(monkeypatch):
    user_a = _user(USER_A_ID, TENANT_A)
    fake = _fake_user_model(find_one=user_a)
    monkeypatch.setattr(infra_auth, "User", fake)

    legacy = _decode(create_access_token({"sub": "juan", "tenant_id": TENANT_A}))
    assert await resolve_user_from_claims(legacy) is user_a
    fake.find_one.assert_awaited_once_with({"username": "juan", "tenant_id": TENANT_A})


@pytest.mark.asyncio
async def test_resolve_rejects_missing_subject():
    assert await resolve_user_from_claims({"tenant_id": TENANT_A}) is None


# --- Activación: username único en toda la plataforma ----------------------


@pytest.mark.asyncio
async def test_generate_unique_username_avoids_names_taken_in_other_tenants(monkeypatch):
    fake = MagicMock()
    # "juan" ya existe (en otra empresa); el primer sufijo está libre.
    fake.find_one = AsyncMock(side_effect=[_user(USER_A_ID, TENANT_A), None])
    monkeypatch.setattr(activation, "User", fake)

    username = await activation.generate_unique_username("Juan")
    assert username.startswith("juan_")
    assert username != "juan"


@pytest.mark.asyncio
async def test_generate_unique_username_keeps_free_name(monkeypatch):
    fake = MagicMock()
    fake.find_one = AsyncMock(return_value=None)
    monkeypatch.setattr(activation, "User", fake)

    assert await activation.generate_unique_username("Maria.Lopez") == "maria.lopez"


@pytest.mark.asyncio
async def test_activation_rejects_email_shared_by_two_accounts(monkeypatch):
    fake = _fake_user_model(
        find_results=[_user(USER_A_ID, TENANT_A), _user(USER_B_ID, TENANT_B)]
    )
    monkeypatch.setattr(activation, "User", fake)

    with pytest.raises(HTTPException) as exc:
        await activation.find_user_by_email_unambiguous("juan@example.com")
    assert exc.value.status_code == 409
