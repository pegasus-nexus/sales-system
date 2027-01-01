"""Invitación por correo a colaboradores SaaS. Requiere MongoDB."""
import re
from types import SimpleNamespace
from uuid import uuid4

import pytest
import pytest_asyncio
from fastapi import HTTPException

import tests.conftest as tc
from app.api.v1.endpoints.saas_staff import (
    SaasStaffInvite,
    delete_saas_staff,
    invite_saas_staff,
    list_saas_staff,
)
from app.application.services.account_activation_service import AccountActivationService
from app.domain.models.account_token import AccountToken
from app.domain.models.tenant import Tenant
from app.domain.models.user import User, UserRole
from app.infrastructure.auth import get_current_user, verify_password
from app.infrastructure.email.factory import EmailProviderFactory
from app.infrastructure.email.mock_provider import MockEmailProvider
from app.infrastructure.email.templates import render_activation_email

CLAVE = "Clave-Segura-1!"
REQ = SimpleNamespace(client=None)


class FakeProvider(MockEmailProvider):
    delivers = True


@pytest_asyncio.fixture
async def correo():
    if not tc.MONGODB_AVAILABLE:
        pytest.skip("MongoDB no disponible")
    provider = FakeProvider()
    EmailProviderFactory.override_provider(provider)
    yield provider
    EmailProviderFactory.override_provider(None)
    patron = {"$regex": "^dev_", "$options": "i"}
    await User.find({"username": patron}).delete()
    await AccountToken.find({"email": patron}).delete()


def _email() -> str:
    return f"dev_{uuid4().hex[:10]}@example.com"


async def _invitar(email: str, nombre: str | None = None) -> dict:
    return await invite_saas_staff(SaasStaffInvite(email=email, full_name=nombre), REQ, current_user=None)


def _token(provider: MockEmailProvider) -> str:
    return re.search(r"/activar-cuenta\?token=([\w-]+)", provider.sent_emails[-1]["text"]).group(1)


async def _activar(token: str) -> dict:
    return await AccountActivationService.complete_activation(token, CLAVE, CLAVE)


async def test_invitado_verifica_correo_y_crea_su_clave(correo):
    email = _email()
    tenants = await Tenant.count()

    res = await _invitar(email)

    assert res["email_sent"] is True
    assert res["staff"]["invitation_pending"] is True
    assert correo.sent_emails[-1]["to"] == email

    sesion = await _activar(_token(correo))
    user = await get_current_user(sesion["access_token"])
    assert user.email == email
    assert user.role == UserRole.SUPERADMIN_STAFF
    assert user.is_email_verified
    assert user.tenant_id is None
    assert verify_password(CLAVE, user.hashed_password)
    assert await Tenant.count() == tenants


async def test_enlace_sirve_una_sola_vez(correo):
    await _invitar(_email())
    token = _token(correo)
    await _activar(token)
    with pytest.raises(HTTPException) as exc:
        await _activar(token)
    assert exc.value.status_code == 400


async def test_reenviar_invalida_el_enlace_anterior_y_no_duplica(correo):
    email = _email()
    await _invitar(email, "Ana")
    viejo = _token(correo)
    await _invitar(email.upper())

    assert await User.find({"email": email}).count() == 1
    assert (await User.find_one({"email": email})).full_name == "Ana"
    with pytest.raises(HTTPException):
        await _activar(viejo)
    await _activar(_token(correo))


@pytest.mark.parametrize(
    ("role", "motivo"),
    [
        (UserRole.SUPERADMIN, "super administrador"),
        (UserRole.CAJERO, "una empresa"),
        (UserRole.CATALOGO_MERCHANT, "catálogo digital"),
    ],
)
async def test_no_invita_un_correo_de_otra_cuenta(correo, role, motivo):
    email = _email()
    user = User(username=email.split("@")[0], email=email, hashed_password="x", role=role)
    await user.insert()
    with pytest.raises(HTTPException) as exc:
        await _invitar(email)
    assert exc.value.status_code == 409
    assert motivo in exc.value.detail
    assert correo.sent_emails == []
    assert (await User.get(user.id)).role == role


async def test_no_reinvita_a_un_colaborador_activo(correo):
    email = _email()
    await _invitar(email)
    await _activar(_token(correo))
    with pytest.raises(HTTPException) as exc:
        await _invitar(email)
    assert exc.value.status_code == 409


async def test_eliminado_no_recupera_el_acceso_solo(correo):
    email = _email()
    user_id = (await _invitar(email))["staff"]["_id"]
    token = _token(correo)
    await delete_saas_staff(user_id, current_user=None)

    assert user_id not in [s["_id"] for s in await list_saas_staff(current_user=None)]
    with pytest.raises(HTTPException) as exc:
        await _activar(token)
    assert exc.value.status_code == 403
    with pytest.raises(HTTPException) as exc:
        await AccountActivationService.request_activation(email, "X")
    assert exc.value.status_code == 403
    assert (await User.find_one({"email": email})).is_active is False


async def test_superadmin_puede_volver_a_invitar_a_un_eliminado(correo):
    email = _email()
    user_id = (await _invitar(email))["staff"]["_id"]
    await _activar(_token(correo))
    await delete_saas_staff(user_id, current_user=None)

    res = await _invitar(email)

    assert res["staff"]["_id"] == user_id
    assert res["staff"]["invitation_pending"] is True
    user = await User.find_one({"email": email})
    assert not verify_password(CLAVE, user.hashed_password)


@pytest.mark.parametrize("provider", [MockEmailProvider(), FakeProvider(should_succeed=False)])
async def test_avisa_si_el_correo_no_salio(correo, provider):
    EmailProviderFactory.override_provider(provider)
    res = await _invitar(_email())
    assert res["email_sent"] is False
    assert "no se pudo enviar" in res["message"]


def test_plantilla_escapa_nombres_y_distingue_invitacion():
    html, text = render_activation_email("<b>X</b>", "https://x.test/a", "<i>Y</i>")
    assert "<b>X</b>" not in html and "<i>Y</i>" not in html
    assert "Gracias por registrarte" in text

    html, text = render_activation_email("Ana", "https://x.test/a", invited=True)
    assert "Te invitaron a colaborar" in html and "Te invitaron a colaborar" in text
    assert "Gracias por registrarte" not in text
