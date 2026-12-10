"""
Fase 1 de gestión de usuarios: login con bloqueo por cuenta, restablecimiento
de contraseña, verificación de correo con código, invitaciones, cierre de
sesiones y permisos entre empresas y sucursales.

Usa un repositorio en memoria (tests/account_fakes.py); no requiere MongoDB.
"""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

import app.application.services.account_security_service as security_module
import app.application.services.login_service as login_module
import app.infrastructure.auth as infra_auth
from app.application.services.account_security_service import AccountSecurityService
from app.application.services.login_service import LoginService
from app.domain.models.user import USER_PRIVATE_FIELDS, UserRole
from app.infrastructure.auth import (
    ALGORITHM,
    SECRET_KEY,
    create_access_token_for_user,
    resolve_user_from_claims,
    verify_password,
)
from app.infrastructure.core.config import settings
from app.infrastructure.email.factory import EmailProviderFactory
from app.infrastructure.email.mock_provider import MockEmailProvider
from tests.account_fakes import (
    SUCURSAL_A1,
    SUCURSAL_A2,
    TENANT_A,
    TENANT_B,
    FakeToken,
    InMemoryAccountRepository,
    code_from,
    fake_user_factory,
    link_token_from,
    make_user,
)

NEW_PASSWORD = "Nueva#Clave9"


@pytest.fixture
def mailbox(monkeypatch):
    provider = MockEmailProvider(should_succeed=True)
    EmailProviderFactory.override_provider(provider)
    monkeypatch.setattr(security_module, "AccountToken", FakeToken)
    monkeypatch.setattr(security_module, "User", fake_user_factory)
    monkeypatch.setattr(login_module, "LoginEvent", lambda **kw: SimpleNamespace(**kw))

    async def fake_unique_username(base):
        return base.strip().lower()

    monkeypatch.setattr(security_module, "generate_unique_username", fake_unique_username)
    yield provider
    EmailProviderFactory.override_provider(None)


def _service(*users):
    repo = InMemoryAccountRepository(users)
    return AccountSecurityService(repo), repo


# --- Login -------------------------------------------------------------------


async def test_login_with_homonyms_authenticates_only_matching_password(mailbox):
    user_a = make_user(tenant_id=TENANT_A, password="ClaveA#123")
    user_b = make_user(tenant_id=TENANT_B, password="ClaveB#123")
    repo = InMemoryAccountRepository([user_a, user_b])

    user = await LoginService(repo).authenticate("JUAN", "ClaveB#123", ip="1.2.3.4")

    assert user is user_b
    assert repo.events[-1].success is True
    assert repo.events[-1].tenant_id == TENANT_B


async def test_login_same_password_in_two_tenants_is_ambiguous(mailbox):
    repo = InMemoryAccountRepository([
        make_user(tenant_id=TENANT_A, password="Igual#123"),
        make_user(tenant_id=TENANT_B, password="Igual#123"),
    ])
    with pytest.raises(HTTPException) as exc:
        await LoginService(repo).authenticate("juan", "Igual#123")
    assert exc.value.status_code == 409


async def test_account_locks_after_max_failures_even_with_correct_password(mailbox):
    user = make_user(password="Correcta#1")
    repo = InMemoryAccountRepository([user])
    service = LoginService(repo)

    for _ in range(settings.LOGIN_MAX_FAILED_ATTEMPTS - 1):
        with pytest.raises(HTTPException) as exc:
            await service.authenticate("juan", "Mala#1234")
        assert exc.value.status_code == 401
    with pytest.raises(HTTPException) as exc:
        await service.authenticate("juan", "Mala#1234")
    assert exc.value.status_code == 423

    with pytest.raises(HTTPException) as exc:
        await service.authenticate("juan", "Correcta#1")
    assert exc.value.status_code == 423


async def test_login_after_lock_expires_resets_counters(mailbox):
    user = make_user(
        password="Correcta#1",
        failed_login_attempts=3,
        locked_until=datetime.now(UTC) - timedelta(minutes=1),
    )
    repo = InMemoryAccountRepository([user])

    assert await LoginService(repo).authenticate("juan", "Correcta#1") is user
    assert user.failed_login_attempts == 0
    assert user.locked_until is None


async def test_unknown_user_is_401_and_recorded(mailbox):
    repo = InMemoryAccountRepository([])
    with pytest.raises(HTTPException) as exc:
        await LoginService(repo).authenticate("nadie", "Clave#123")
    assert exc.value.status_code == 401
    assert repo.events[-1].reason == "UNKNOWN"


# --- Sesiones (token_version) -------------------------------------------------


async def test_revoked_session_token_is_rejected(mailbox, monkeypatch):
    user = make_user()
    old_token = create_access_token_for_user(user)
    service, _ = _service(user)

    await service.revoke_my_sessions(user)

    class FakeUserModel:
        @staticmethod
        async def get(_):
            return user

    monkeypatch.setattr(infra_auth, "User", FakeUserModel)
    import jwt

    old = jwt.decode(old_token, SECRET_KEY, algorithms=[ALGORITHM])
    new = jwt.decode(create_access_token_for_user(user), SECRET_KEY, algorithms=[ALGORITHM])
    assert await resolve_user_from_claims(old) is None
    assert await resolve_user_from_claims(new) is user


async def test_change_password_revokes_sessions(mailbox):
    user = make_user(password="Actual#123")
    service, _ = _service(user)

    await service.change_password(user, "Actual#123", NEW_PASSWORD)

    assert user.token_version == 1
    assert verify_password(NEW_PASSWORD, user.hashed_password)
    with pytest.raises(HTTPException):
        await service.change_password(user, "Incorrecta#1", "Otra#Clave99")


# --- Restablecer contraseña ---------------------------------------------------


async def test_forgot_password_sends_link_and_reset_works_once(mailbox):
    user = make_user(password="Vieja#1234")
    service, _ = _service(user)

    result = await service.request_password_reset("juan@example.com")
    assert "Si existe una cuenta" in result["message"]
    assert len(mailbox.sent_emails) == 1
    raw = link_token_from(mailbox.sent_emails[0])

    await service.reset_password(raw, NEW_PASSWORD, NEW_PASSWORD)
    assert verify_password(NEW_PASSWORD, user.hashed_password)
    assert user.token_version == 1
    assert mailbox.sent_emails[-1]["subject"] == "Aviso de seguridad de tu cuenta"

    with pytest.raises(HTTPException) as exc:
        await service.reset_password(raw, "Otra#Clave99", "Otra#Clave99")
    assert exc.value.status_code == 400


@pytest.mark.parametrize(
    "users",
    [
        [],  # no existe
        [make_user(is_email_verified=False)],  # correo ficticio sin verificar
        [make_user(tenant_id=TENANT_A), make_user(tenant_id=TENANT_B)],  # ambiguo
    ],
)
async def test_forgot_password_is_generic_and_sends_nothing(mailbox, users):
    service, _ = _service(*users)
    result = await service.request_password_reset("juan@example.com")
    assert "Si existe una cuenta" in result["message"]
    assert mailbox.sent_emails == []


async def test_reset_link_dies_if_email_changed_after_sending(mailbox):
    user = make_user()
    service, _ = _service(user)
    await service.request_password_reset("juan")
    raw = link_token_from(mailbox.sent_emails[0])

    user.email = "otro@example.com"
    with pytest.raises(HTTPException):
        await service.reset_password(raw, NEW_PASSWORD, NEW_PASSWORD)


# --- Verificar / cambiar correo con código -------------------------------------


async def test_unverified_user_verifies_real_email_with_code(mailbox):
    user = make_user(email="juan@ficticio.local", is_email_verified=False)
    service, _ = _service(user)

    await service.request_email_code(user, "Juan.Real@gmail.com")
    assert mailbox.sent_emails[0]["to"] == "juan.real@gmail.com"
    await service.confirm_email_code(user, code_from(mailbox.sent_emails[0]))

    assert user.email == "juan.real@gmail.com"
    assert user.is_email_verified is True


async def test_code_is_burned_after_max_wrong_attempts(mailbox):
    user = make_user(is_email_verified=False)
    service, _ = _service(user)
    await service.request_email_code(user, "nuevo@example.com")
    good = code_from(mailbox.sent_emails[0])
    wrong = "000000" if good != "000000" else "111111"

    for _ in range(settings.EMAIL_CODE_MAX_ATTEMPTS):
        with pytest.raises(HTTPException):
            await service.confirm_email_code(user, wrong)
    with pytest.raises(HTTPException):
        await service.confirm_email_code(user, good)
    assert user.is_email_verified is False


async def test_code_from_one_user_does_not_work_for_another(mailbox):
    alice = make_user(username="alice", email="alice@x.com", is_email_verified=False)
    bob = make_user(username="bob", email="bob@x.com", is_email_verified=False)
    service, _ = _service(alice, bob)
    await service.request_email_code(alice, "alice.real@x.com")
    await service.request_email_code(bob, "bob.real@x.com")
    alice_code = code_from(mailbox.sent_emails[0])
    bob_code = code_from(mailbox.sent_emails[1])
    if alice_code == bob_code:
        pytest.skip("Coincidencia aleatoria de códigos")

    with pytest.raises(HTTPException):
        await service.confirm_email_code(bob, alice_code)


async def test_changing_verified_email_requires_password_and_notifies_old(mailbox):
    user = make_user(email="viejo@example.com", password="Actual#123")
    service, _ = _service(user)

    with pytest.raises(HTTPException):
        await service.request_email_code(user, "nuevo@example.com")
    with pytest.raises(HTTPException):
        await service.request_email_code(user, "nuevo@example.com", "Mala#1234")

    await service.request_email_code(user, "nuevo@example.com", "Actual#123")
    await service.confirm_email_code(user, code_from(mailbox.sent_emails[-1]))

    assert user.email == "nuevo@example.com"
    assert mailbox.sent_emails[-1]["to"] == "viejo@example.com"


async def test_email_already_used_by_another_account_is_rejected(mailbox):
    user = make_user(username="ana", email="ana@x.com", is_email_verified=False)
    other = make_user(username="beto", email="beto@x.com", tenant_id=TENANT_B)
    service, _ = _service(user, other)
    with pytest.raises(HTTPException) as exc:
        await service.request_email_code(user, "BETO@x.com")
    assert exc.value.status_code == 409


# --- Invitaciones ---------------------------------------------------------------


async def test_branch_admin_invites_into_own_branch_only(mailbox):
    admin = make_user(username="adminsuc", email="as@x.com", role=UserRole.ADMIN_SUCURSAL, sucursal_id=SUCURSAL_A1)
    service, repo = _service(admin)

    result = await service.invite_user(admin, "Caja Uno", "caja1@x.com", "CAJERO", sucursal_id=SUCURSAL_A2)
    invited = await repo.get_user(result["user_id"])
    assert invited.sucursal_id == SUCURSAL_A1
    assert invited.tenant_id == TENANT_A
    assert invited.invitation_pending is True

    with pytest.raises(HTTPException) as exc:
        await service.invite_user(admin, "Otro Admin", "oa@x.com", "ADMIN_SUCURSAL")
    assert exc.value.status_code == 403


async def test_matriz_admin_cannot_invite_into_foreign_branch(mailbox):
    admin = make_user(username="dueno", email="d@x.com", role=UserRole.ADMIN_MATRIZ, sucursal_id=None)
    service, repo = _service(admin)
    repo.sucursales["64c0000000000000000000b1"] = TENANT_B

    with pytest.raises(HTTPException) as exc:
        await service.invite_user(admin, "X", "x@x.com", "CAJERO", sucursal_id="64c0000000000000000000b1")
    assert exc.value.status_code == 400


async def test_accept_invitation_sets_password_and_verifies_email(mailbox):
    admin = make_user(username="dueno", email="d@x.com", role=UserRole.ADMIN_MATRIZ, sucursal_id=None)
    service, _ = _service(admin)
    result = await service.invite_user(admin, "Caja Dos", "caja2@x.com", "CAJERO", sucursal_id=SUCURSAL_A2)
    raw = link_token_from(mailbox.sent_emails[-1])

    info = await service.verify_invitation(raw)
    assert info["business_name"] == "Taboada"

    user = await service.accept_invitation(raw, NEW_PASSWORD, NEW_PASSWORD)
    assert user.id == result["user_id"]
    assert user.invitation_pending is False
    assert user.is_email_verified is True
    assert verify_password(NEW_PASSWORD, user.hashed_password)

    with pytest.raises(HTTPException):
        await service.accept_invitation(raw, "Otra#Clave99", "Otra#Clave99")


# --- Permisos sobre otros usuarios -----------------------------------------------


async def test_admin_cannot_touch_user_of_another_tenant(mailbox):
    admin = make_user(username="dueno", email="d@x.com", role=UserRole.ADMIN_MATRIZ, sucursal_id=None)
    foreign = make_user(username="ajeno", email="ajeno@x.com", tenant_id=TENANT_B)
    service, _ = _service(admin, foreign)

    for action in (service.admin_send_password_reset, service.admin_revoke_sessions, service.user_login_events):
        with pytest.raises(HTTPException) as exc:
            await action(admin, foreign.id)
        assert exc.value.status_code == 404
    assert foreign.token_version == 0


async def test_branch_admin_cannot_manage_other_branch(mailbox):
    admin = make_user(username="adminsuc", email="as@x.com", role=UserRole.ADMIN_SUCURSAL, sucursal_id=SUCURSAL_A1)
    other_branch = make_user(username="caja9", email="c9@x.com", sucursal_id=SUCURSAL_A2)
    service, _ = _service(admin, other_branch)

    with pytest.raises(HTTPException) as exc:
        await service.admin_revoke_sessions(admin, other_branch.id)
    assert exc.value.status_code == 403


async def test_admin_reset_requires_verified_email(mailbox):
    admin = make_user(username="dueno", email="d@x.com", role=UserRole.ADMIN_MATRIZ, sucursal_id=None)
    cajero = make_user(username="caja", email="caja@ficticio.local", is_email_verified=False)
    service, _ = _service(admin, cajero)

    with pytest.raises(HTTPException) as exc:
        await service.admin_send_password_reset(admin, cajero.id)
    assert exc.value.status_code == 400
    assert mailbox.sent_emails == []


# --- Rutas y exposición de datos ------------------------------------------------


def test_private_fields_never_include_secrets_in_responses():
    assert {"hashed_password", "password_history", "token_version"} <= USER_PRIVATE_FIELDS


def test_frontend_auth_paths_are_mounted():
    from app.main import app

    paths = {getattr(r, "path", "") for r in app.routes}
    for path in (
        "/api/v1/auth/change-password",
        "/api/v1/auth/request-activation",
        "/api/v1/auth/complete-activation",
        "/api/v1/auth/verify-activation-token",
        "/api/v1/auth/users/me/profile",
        "/api/v1/auth/password/forgot",
        "/api/v1/auth/password/reset",
        "/api/v1/auth/email/code",
        "/api/v1/auth/email/verify",
        "/api/v1/auth/invitation/accept",
        "/api/v1/users/invitations",
        "/api/v1/users/{user_id}/sessions/revoke",
    ):
        assert path in paths, path
