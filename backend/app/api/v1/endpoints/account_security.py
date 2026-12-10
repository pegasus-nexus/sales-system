"""
Endpoints de seguridad de cuentas: recuperación de contraseña, verificación de
correo con código, invitaciones, cierre de sesiones e historial de accesos.
"""

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, EmailStr, Field

from app.application.services.account_security_service import AccountSecurityService
from app.domain.models.user import User, UserRole
from app.infrastructure.auth import (
    create_access_token_for_user,
    get_current_active_user,
    require_roles,
)
from app.infrastructure.core.rate_limit import limiter
from app.infrastructure.repositories.mongo_account_repository import (
    MongoAccountRepository,
)

router = APIRouter()

user_managers = require_roles([UserRole.ADMIN_MATRIZ, UserRole.ADMIN_SUCURSAL])


def get_account_security_service() -> AccountSecurityService:
    return AccountSecurityService(MongoAccountRepository())


def _session_response(user: User, message: str) -> dict:
    return {
        "message": message,
        "access_token": create_access_token_for_user(user),
        "token_type": "bearer",
        "role": user.role,
    }


# --- Esquemas -----------------------------------------------------------------


class ForgotPasswordInput(BaseModel):
    identifier: str = Field(..., min_length=1, max_length=254, description="Usuario o correo")


class TokenPasswordInput(BaseModel):
    token: str = Field(..., min_length=10, max_length=200)
    password: str = Field(..., max_length=128)
    password_confirm: str = Field(..., max_length=128)


class EmailCodeRequestInput(BaseModel):
    email: EmailStr
    current_password: str | None = Field(default=None, max_length=128)


class EmailCodeConfirmInput(BaseModel):
    code: str = Field(..., pattern=r"^\d{6}$")


class InviteUserInput(BaseModel):
    full_name: str = Field(..., min_length=1, max_length=120)
    email: EmailStr
    role: str
    sucursal_id: str | None = None
    username: str | None = Field(default=None, min_length=3, max_length=60, pattern=r"^[A-Za-z0-9._-]+$")


# --- Recuperación de contraseña (público) ------------------------------------


@router.post("/auth/password/forgot")
@limiter.limit("5/minute")
async def forgot_password(
    request: Request,
    data: ForgotPasswordInput,
    service: AccountSecurityService = Depends(get_account_security_service),
):
    ip = request.client.host if request.client else None
    return await service.request_password_reset(data.identifier, ip)


@router.get("/auth/password/reset/verify")
@limiter.limit("20/minute")
async def verify_password_reset(
    request: Request,
    token: str,
    service: AccountSecurityService = Depends(get_account_security_service),
):
    return await service.verify_password_reset(token)


@router.post("/auth/password/reset")
@limiter.limit("5/minute")
async def reset_password(
    request: Request,
    data: TokenPasswordInput,
    service: AccountSecurityService = Depends(get_account_security_service),
):
    return await service.reset_password(data.token, data.password, data.password_confirm)


# --- Invitaciones (público: lo abre la persona invitada) ----------------------


@router.get("/auth/invitation/verify")
@limiter.limit("20/minute")
async def verify_invitation(
    request: Request,
    token: str,
    service: AccountSecurityService = Depends(get_account_security_service),
):
    return await service.verify_invitation(token)


@router.post("/auth/invitation/accept")
@limiter.limit("5/minute")
async def accept_invitation(
    request: Request,
    data: TokenPasswordInput,
    service: AccountSecurityService = Depends(get_account_security_service),
):
    user = await service.accept_invitation(data.token, data.password, data.password_confirm)
    return _session_response(user, "¡Cuenta activada!")


# --- Mi cuenta (autenticado) --------------------------------------------------


@router.post("/auth/email/code")
@limiter.limit("5/minute")
async def request_email_code(
    request: Request,
    data: EmailCodeRequestInput,
    current_user: User = Depends(get_current_active_user),
    service: AccountSecurityService = Depends(get_account_security_service),
):
    return await service.request_email_code(current_user, data.email, data.current_password)


@router.post("/auth/email/verify")
@limiter.limit("10/minute")
async def confirm_email_code(
    request: Request,
    data: EmailCodeConfirmInput,
    current_user: User = Depends(get_current_active_user),
    service: AccountSecurityService = Depends(get_account_security_service),
):
    return await service.confirm_email_code(current_user, data.code)


@router.post("/auth/sessions/revoke")
async def revoke_my_sessions(
    current_user: User = Depends(get_current_active_user),
    service: AccountSecurityService = Depends(get_account_security_service),
):
    """Cierra todas las sesiones y devuelve un token nuevo para la sesión actual."""
    user = await service.revoke_my_sessions(current_user)
    return _session_response(user, "Se cerraron todas tus otras sesiones.")


@router.get("/auth/me/login-events")
async def my_login_events(
    current_user: User = Depends(get_current_active_user),
    service: AccountSecurityService = Depends(get_account_security_service),
):
    return await service.my_login_events(current_user)


# --- Gestión de usuarios (administradores) ------------------------------------


@router.post("/users/invitations")
@limiter.limit("20/minute")
async def invite_user(
    request: Request,
    data: InviteUserInput,
    current_user: User = Depends(user_managers),
    service: AccountSecurityService = Depends(get_account_security_service),
):
    return await service.invite_user(
        current_user, data.full_name, data.email, data.role, data.sucursal_id, data.username
    )


@router.post("/users/{user_id}/invitation/resend")
@limiter.limit("10/minute")
async def resend_invitation(
    request: Request,
    user_id: str,
    current_user: User = Depends(user_managers),
    service: AccountSecurityService = Depends(get_account_security_service),
):
    return await service.resend_invitation(current_user, user_id)


@router.post("/users/{user_id}/password-reset")
@limiter.limit("10/minute")
async def send_password_reset(
    request: Request,
    user_id: str,
    current_user: User = Depends(user_managers),
    service: AccountSecurityService = Depends(get_account_security_service),
):
    return await service.admin_send_password_reset(current_user, user_id)


@router.post("/users/{user_id}/sessions/revoke")
async def revoke_user_sessions(
    user_id: str,
    current_user: User = Depends(user_managers),
    service: AccountSecurityService = Depends(get_account_security_service),
):
    return await service.admin_revoke_sessions(current_user, user_id)


@router.get("/users/{user_id}/login-events")
async def user_login_events(
    user_id: str,
    current_user: User = Depends(user_managers),
    service: AccountSecurityService = Depends(get_account_security_service),
):
    return await service.user_login_events(current_user, user_id)
