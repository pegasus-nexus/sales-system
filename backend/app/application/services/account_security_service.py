"""
Seguridad de cuentas: restablecer contraseña, verificar o cambiar el correo con
un código, invitar usuarios, cerrar sesiones y consultar inicios de sesión.

Principios:
- Los tokens y códigos se guardan solo como hash, sirven una vez y vencen.
- Las respuestas públicas no revelan si un correo existe.
- Un enlace o código se envía solo a un correo que la persona controla.
"""

import logging
from datetime import timedelta

from fastapi import HTTPException, status

from app.application.services.account_activation_service import generate_unique_username
from app.application.services.account_policy import (
    INVITABLE_ROLES,
    apply_new_password,
    as_aware,
    assert_can_manage,
    codes_match,
    hash_email_code,
    hash_link_token,
    new_email_code,
    new_link_token,
    now_utc,
    revoke_sessions,
    unusable_password_hash,
)
from app.domain.models.account_token import AccountToken, AccountTokenType
from app.domain.models.user import User, UserRole
from app.domain.repositories.account_repository import IAccountRepository
from app.infrastructure.auth import verify_password
from app.infrastructure.core.config import settings
from app.infrastructure.email import account_templates as templates
from app.infrastructure.email.factory import EmailProviderFactory

logger = logging.getLogger(__name__)

GENERIC_RESET_MESSAGE = (
    "Si existe una cuenta con un correo verificado para esos datos, "
    "te enviamos un enlace para restablecer tu contraseña."
)
LOGIN_EVENTS_LIMIT = 50


def _display_name(user: User) -> str:
    return user.full_name or user.username


def _frontend_url(path: str, raw_token: str) -> str:
    return f"{settings.FRONTEND_URL.rstrip('/')}{path}?token={raw_token}"


class AccountSecurityService:
    def __init__(self, repo: IAccountRepository):
        self.repo = repo

    # --- Correo ---------------------------------------------------------------

    async def _send(self, to_email: str, subject: str, content: tuple[str, str]) -> bool:
        html, text = content
        try:
            return await EmailProviderFactory.get_provider().send_email(
                to_email=to_email, subject=subject, html_content=html, text_content=text
            )
        except Exception:
            logger.exception("[AccountSecurity] Falló el envío de correo")
            return False

    async def _send_or_fail(self, to_email: str, subject: str, content: tuple[str, str]) -> None:
        if not await self._send(to_email, subject, content):
            raise HTTPException(
                status.HTTP_502_BAD_GATEWAY,
                "No pudimos enviar el correo. Intenta de nuevo en unos minutos.",
            )

    async def _notify(self, user: User, email: str | None, description: str) -> None:
        """Aviso de seguridad: si falla el envío, no se revierte el cambio."""
        if email:
            await self._send(
                email,
                "Aviso de seguridad de tu cuenta",
                templates.render_security_notice_email(_display_name(user), description),
            )

    # --- Tokens de enlace -----------------------------------------------------

    async def _issue_link_token(
        self, user: User, token_type: str, expires: timedelta, ip: str | None = None
    ) -> str:
        user_id = str(user.id)
        await self.repo.invalidate_user_tokens(user_id, token_type)
        raw, token_hash = new_link_token()
        await self.repo.insert_token(
            AccountToken(
                email=user.email,
                token_hash=token_hash,
                token_type=token_type,
                tenant_id=user.tenant_id,
                user_id=user_id,
                expires_at=now_utc() + expires,
                created_by_ip=ip,
            )
        )
        return raw

    async def _consume_link_token(self, raw: str, token_type: str) -> tuple[AccountToken, User]:
        """Valida un enlace sin marcarlo como usado. Devuelve el token y su usuario."""
        invalid = HTTPException(status.HTTP_400_BAD_REQUEST, "El enlace es inválido o ya venció.")
        if not raw or not raw.strip():
            raise invalid
        token = await self.repo.find_token_by_hash(hash_link_token(raw), token_type)
        if token is None or not token.is_valid() or not token.user_id:
            raise invalid
        user = await self.repo.get_user(token.user_id)
        if user is None or not user.is_active or user.tenant_id != token.tenant_id:
            raise invalid
        # Si el correo cambió después de enviar el enlace, el enlace ya no vale.
        if (user.email or "").lower() != (token.email or "").lower():
            raise invalid
        return token, user

    async def _mark_used(self, token: AccountToken) -> None:
        token.used_at = now_utc()
        await self.repo.save_token(token)

    # --- Restablecer contraseña ----------------------------------------------

    async def request_password_reset(self, identifier: str, ip: str | None = None) -> dict:
        """Siempre responde lo mismo, exista o no la cuenta."""
        users = await self.repo.find_users_by_identifier(identifier.strip(), limit=2)
        eligible = [u for u in users if u.is_active and u.email and u.is_email_verified]
        # Varias cuentas con el mismo dato: no sabemos a cuál enviar, no se envía.
        if len(users) == 1 and len(eligible) == 1:
            user = eligible[0]
            minutes = settings.PASSWORD_RESET_TOKEN_EXPIRE_MINUTES
            raw = await self._issue_link_token(
                user, AccountTokenType.PASSWORD_RESET, timedelta(minutes=minutes), ip
            )
            await self._send(
                user.email,
                "Restablece tu contraseña",
                templates.render_password_reset_email(
                    _display_name(user), _frontend_url("/restablecer-contrasena", raw), minutes
                ),
            )
        return {"message": GENERIC_RESET_MESSAGE}

    async def verify_password_reset(self, raw: str) -> dict:
        _, user = await self._consume_link_token(raw, AccountTokenType.PASSWORD_RESET)
        return {"valid": True, "username": user.username}

    async def reset_password(self, raw: str, password: str, password_confirm: str) -> dict:
        if password != password_confirm:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Las contraseñas no coinciden.")
        token, user = await self._consume_link_token(raw, AccountTokenType.PASSWORD_RESET)
        apply_new_password(user, password)
        await self.repo.save_user(user)
        await self._mark_used(token)
        await self._notify(user, user.email, "La contraseña de tu cuenta fue restablecida y se cerraron todas tus sesiones.")
        return {"message": "Contraseña actualizada. Ya puedes iniciar sesión."}

    async def admin_send_password_reset(self, actor: User, user_id: str) -> dict:
        target = await self._get_managed_user(actor, user_id)
        if not target.email or not target.is_email_verified:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                "El usuario no tiene un correo verificado. Pídele que verifique su correo "
                "o asígnale una contraseña manualmente.",
            )
        minutes = settings.PASSWORD_RESET_TOKEN_EXPIRE_MINUTES
        raw = await self._issue_link_token(target, AccountTokenType.PASSWORD_RESET, timedelta(minutes=minutes))
        await self._send_or_fail(
            target.email,
            "Restablece tu contraseña",
            templates.render_password_reset_email(
                _display_name(target), _frontend_url("/restablecer-contrasena", raw), minutes
            ),
        )
        return {"message": f"Enviamos el enlace de restablecimiento a {target.email}."}

    async def change_password(self, user: User, current_password: str, new_password: str) -> User:
        if not verify_password(current_password, user.hashed_password):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "La contraseña actual es incorrecta")
        apply_new_password(user, new_password)
        await self.repo.save_user(user)
        if user.is_email_verified:
            await self._notify(user, user.email, "La contraseña de tu cuenta fue cambiada y se cerraron tus otras sesiones.")
        return user

    # --- Verificar o cambiar el correo con código -----------------------------

    async def request_email_code(
        self, user: User, email: str, current_password: str | None = None
    ) -> dict:
        new_email = email.strip().lower()
        changing = (user.email or "").lower() != new_email
        # Cambiar un correo ya verificado exige la contraseña: evita que una
        # sesión robada desvíe la recuperación de la cuenta.
        if changing and user.is_email_verified:
            if not current_password or not verify_password(current_password, user.hashed_password):
                raise HTTPException(status.HTTP_400_BAD_REQUEST, "La contraseña actual es incorrecta.")
        if await self.repo.email_in_use(new_email, exclude_user_id=str(user.id)):
            raise HTTPException(status.HTTP_409_CONFLICT, "Este correo ya está en uso por otra cuenta.")

        user_id = str(user.id)
        await self.repo.invalidate_user_tokens(user_id, AccountTokenType.EMAIL_CODE)
        code = new_email_code()
        minutes = settings.EMAIL_CODE_EXPIRE_MINUTES
        await self.repo.insert_token(
            AccountToken(
                email=new_email,
                token_hash=hash_email_code(user_id, code),
                token_type=AccountTokenType.EMAIL_CODE,
                tenant_id=user.tenant_id,
                user_id=user_id,
                expires_at=now_utc() + timedelta(minutes=minutes),
            )
        )
        await self._send_or_fail(
            new_email,
            "Tu código de verificación",
            templates.render_email_code_email(_display_name(user), code, minutes),
        )
        return {"message": f"Enviamos un código de 6 dígitos a {new_email}.", "email": new_email}

    async def confirm_email_code(self, user: User, code: str) -> dict:
        user_id = str(user.id)
        token = await self.repo.find_latest_unused_token(user_id, AccountTokenType.EMAIL_CODE)
        invalid = HTTPException(status.HTTP_400_BAD_REQUEST, "El código es incorrecto o ya venció. Solicita uno nuevo.")
        if token is None or not token.is_valid():
            raise invalid
        if token.attempts >= settings.EMAIL_CODE_MAX_ATTEMPTS:
            await self._mark_used(token)
            raise invalid
        if not codes_match(token.token_hash, user_id, code or ""):
            token.attempts += 1
            if token.attempts >= settings.EMAIL_CODE_MAX_ATTEMPTS:
                token.used_at = now_utc()
            await self.repo.save_token(token)
            raise invalid
        # El correo pudo ser tomado por otra cuenta mientras el código estaba vigente.
        if await self.repo.email_in_use(token.email, exclude_user_id=user_id):
            await self._mark_used(token)
            raise HTTPException(status.HTTP_409_CONFLICT, "Este correo ya está en uso por otra cuenta.")

        old_email = user.email
        old_verified = user.is_email_verified
        user.email = token.email
        user.is_email_verified = True
        await self.repo.save_user(user)
        await self._mark_used(token)
        if old_email and old_verified and old_email.lower() != token.email.lower():
            await self._notify(user, old_email, f"El correo de tu cuenta se cambió a {token.email}.")
        return {"message": "Correo verificado.", "email": user.email, "is_email_verified": True}

    # --- Invitaciones ---------------------------------------------------------

    async def invite_user(
        self,
        actor: User,
        full_name: str,
        email: str,
        role: str,
        sucursal_id: str | None = None,
        username: str | None = None,
    ) -> dict:
        allowed = INVITABLE_ROLES.get(actor.role)
        if not allowed or not actor.tenant_id:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "No tienes permisos para invitar usuarios.")
        try:
            role_enum = UserRole(role)
        except ValueError:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Rol inválido.") from None
        if role_enum not in allowed:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "No puedes asignar ese rol.")

        if actor.role == UserRole.ADMIN_SUCURSAL:
            if not actor.sucursal_id:
                raise HTTPException(status.HTTP_403_FORBIDDEN, "Tu cuenta no tiene una sucursal asignada.")
            sucursal_id = actor.sucursal_id
        elif sucursal_id and not await self.repo.sucursal_belongs_to_tenant(sucursal_id, actor.tenant_id):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "La sucursal no pertenece a tu empresa.")

        clean_email = email.strip().lower()
        if await self.repo.email_in_use(clean_email):
            raise HTTPException(status.HTTP_409_CONFLICT, "Este correo ya está en uso por otra cuenta.")
        if username:
            clean_username = username.strip().lower()
            if await self.repo.username_taken(clean_username):
                raise HTTPException(status.HTTP_409_CONFLICT, "Ese nombre de usuario ya existe.")
        else:
            clean_username = await generate_unique_username(clean_email.split("@")[0])

        user = await self.repo.insert_user(
            User(
                username=clean_username,
                email=clean_email,
                hashed_password=unusable_password_hash(),
                full_name=full_name.strip() or clean_username,
                role=role_enum,
                tenant_id=actor.tenant_id,
                sucursal_id=sucursal_id,
                is_email_verified=False,
                invitation_pending=True,
            )
        )
        await self._send_invitation(actor, user)
        return {"message": f"Invitación enviada a {clean_email}.", "user_id": str(user.id), "username": user.username}

    async def resend_invitation(self, actor: User, user_id: str) -> dict:
        target = await self._get_managed_user(actor, user_id)
        if not target.invitation_pending:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Este usuario ya activó su cuenta.")
        await self._send_invitation(actor, target)
        return {"message": f"Invitación reenviada a {target.email}."}

    async def _send_invitation(self, actor: User, user: User) -> None:
        hours = settings.INVITATION_TOKEN_EXPIRE_HOURS
        raw = await self._issue_link_token(user, AccountTokenType.INVITATION, timedelta(hours=hours))
        business = await self.repo.get_tenant_name(user.tenant_id)
        await self._send_or_fail(
            user.email,
            f"Te invitaron a {business or 'Pegasus Nexus'}",
            templates.render_invitation_email(
                _display_name(user), business, _display_name(actor),
                _frontend_url("/aceptar-invitacion", raw), hours,
            ),
        )

    async def verify_invitation(self, raw: str) -> dict:
        _, user = await self._consume_link_token(raw, AccountTokenType.INVITATION)
        return {
            "valid": True,
            "email": user.email,
            "full_name": user.full_name,
            "username": user.username,
            "business_name": await self.repo.get_tenant_name(user.tenant_id),
        }

    async def accept_invitation(self, raw: str, password: str, password_confirm: str) -> User:
        if password != password_confirm:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Las contraseñas no coinciden.")
        token, user = await self._consume_link_token(raw, AccountTokenType.INVITATION)
        apply_new_password(user, password)
        # Abrir el enlace enviado a ese correo demuestra que la persona lo controla.
        user.is_email_verified = True
        await self.repo.save_user(user)
        await self._mark_used(token)
        return user

    # --- Sesiones e historial -------------------------------------------------

    async def revoke_my_sessions(self, user: User) -> User:
        revoke_sessions(user)
        await self.repo.save_user(user)
        return user

    async def admin_revoke_sessions(self, actor: User, user_id: str) -> dict:
        target = await self._get_managed_user(actor, user_id)
        revoke_sessions(target)
        await self.repo.save_user(target)
        return {"message": "Se cerraron todas las sesiones del usuario."}

    async def my_login_events(self, user: User) -> list[dict]:
        events = await self.repo.list_login_events(user.tenant_id, str(user.id), LOGIN_EVENTS_LIMIT)
        return [_event_dict(e) for e in events]

    async def user_login_events(self, actor: User, user_id: str) -> list[dict]:
        target = await self._get_managed_user(actor, user_id)
        events = await self.repo.list_login_events(target.tenant_id, str(target.id), LOGIN_EVENTS_LIMIT)
        return [_event_dict(e) for e in events]

    async def _get_managed_user(self, actor: User, user_id: str) -> User:
        target = await self.repo.get_user(user_id)
        if target is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Usuario no encontrado.")
        assert_can_manage(actor, target)
        return target


def _event_dict(event) -> dict:
    return {
        "success": event.success,
        "reason": event.reason,
        "ip": event.ip,
        "user_agent": event.user_agent,
        "created_at": as_aware(event.created_at),
    }
