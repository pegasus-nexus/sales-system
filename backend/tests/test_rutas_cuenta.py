"""Las direcciones que usa el frontend para cuentas deben existir y funcionar por HTTP."""
import re
from uuid import uuid4

import httpx
import pytest

import tests.conftest as tc
from app.domain.models.account_token import AccountToken
from app.domain.models.user import User
from app.infrastructure.email.factory import EmailProviderFactory
from app.infrastructure.email.mock_provider import MockEmailProvider
from app.main import app

CLAVE = "Clave-Segura-1!"


def _cliente() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test/api/v1"
    )


@pytest.mark.parametrize(
    ("metodo", "ruta"),
    [
        ("post", "/auth/request-activation"),
        ("get", "/auth/verify-activation-token"),
        ("post", "/auth/complete-activation"),
        ("post", "/auth/change-password"),
        ("get", "/auth/login-branding"),
        ("put", "/users/me/profile"),
        ("post", "/system-monitor/admin-invite"),
        ("post", "/system-monitor/setup-password"),
        ("post", "/saas-staff/invite"),
    ],
)
def test_ruta_que_usa_el_frontend_existe(metodo, ruta):
    assert metodo in app.openapi()["paths"].get(f"/api/v1{ruta}", {})


async def test_enlace_del_correo_funciona_por_http():
    if not tc.MONGODB_AVAILABLE:
        pytest.skip("MongoDB no disponible")
    from app.application.services.staff_invitation_service import StaffInvitationService

    email = f"ruta_{uuid4().hex[:10]}@example.com"
    correo = MockEmailProvider()
    EmailProviderFactory.override_provider(correo)
    try:
        await StaffInvitationService.invite(email)
        token = re.search(r"token=([\w-]+)", correo.sent_emails[-1]["text"]).group(1)

        async with _cliente() as http:
            res = await http.get("/auth/verify-activation-token", params={"token": token})
            assert res.status_code == 200
            assert res.json()["email"] == email

            res = await http.post(
                "/auth/complete-activation",
                json={"token": token, "password": CLAVE, "password_confirm": CLAVE},
            )
            assert res.status_code == 200
            sesion = {"Authorization": f"Bearer {res.json()['access_token']}"}

            res = await http.get("/users/me", headers=sesion)
            assert res.json()["email"] == email

            res = await http.post(
                "/auth/change-password",
                headers=sesion,
                json={"current_password": CLAVE, "new_password": "Otra-Clave-2!"},
            )
            assert res.status_code == 200

            res = await http.post("/token", data={"username": email, "password": "Otra-Clave-2!"})
            assert res.status_code == 200
    finally:
        EmailProviderFactory.override_provider(None)
        await User.find({"email": email}).delete()
        await AccountToken.find({"email": email}).delete()
