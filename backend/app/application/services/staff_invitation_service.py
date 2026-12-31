"""Invitación por correo a colaboradores SaaS (SUPERADMIN_STAFF)."""
import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from app.domain.models.account_token import AccountToken
from app.domain.models.user import User, UserRole
from app.infrastructure.auth import get_password_hash
from app.infrastructure.core.config import settings
from app.infrastructure.email.factory import EmailProviderFactory
from app.infrastructure.email.templates import render_activation_email
from app.infrastructure.usernames import exact_ci, unique_username


class StaffInvitationConflictError(ValueError):
    """El correo ya pertenece a una cuenta que no se puede invitar."""


def _conflict_message(email: str, role: UserRole) -> str:
    owner = {
        UserRole.CATALOGO_MERCHANT: "ya tiene un catálogo digital",
        UserRole.SUPERADMIN: "ya es super administrador",
    }.get(role, "ya se usa en la cuenta de una empresa")
    return (
        f"{email} {owner}. Por ahora cada correo sirve para un solo tipo de cuenta: "
        "invítalo con otro correo."
    )


def is_invitation_pending(user: User) -> bool:
    """La persona aún no verificó su correo ni ha entrado nunca."""
    return not user.is_email_verified and user.last_active_at is None


class StaffInvitationService:
    @classmethod
    async def invite(
        cls, email: str, full_name: str | None = None, ip_address: str | None = None
    ) -> tuple[User, bool]:
        """Crea (o reutiliza) la cuenta pendiente y envía el enlace. Devuelve si el correo salió."""
        clean_email = email.strip().lower()
        user = await cls._pending_user(clean_email, (full_name or "").strip())
        raw_token = await cls._new_token(user, ip_address)

        html, text = render_activation_email(
            user_name=user.full_name or "",
            activation_url=f"{settings.FRONTEND_URL.rstrip('/')}/activar-cuenta?token={raw_token}",
            expire_hours=settings.EMAIL_VERIFICATION_TOKEN_EXPIRE_HOURS,
            invited=True,
        )
        provider = EmailProviderFactory.get_provider()
        accepted = await provider.send_email(
            to_email=str(user.email),
            subject="Te invitaron a colaborar en Pegasus SalesSystem",
            html_content=html,
            text_content=text,
        )
        return user, accepted and provider.delivers

    @staticmethod
    async def _pending_user(email: str, full_name: str) -> User:
        matches = await User.find({"email": exact_ci(email)}).to_list()
        if not matches:
            username = await unique_username(email.split("@")[0])
            user = User(
                username=username,
                email=email,
                full_name=full_name or username,
                # Nadie conoce esta clave: solo sirve la que cree el invitado.
                hashed_password=get_password_hash(secrets.token_urlsafe(24)),
                role=UserRole.SUPERADMIN_STAFF,
            )
            await user.insert()
            return user

        user = matches[0]
        if len(matches) > 1 or user.role != UserRole.SUPERADMIN_STAFF:
            raise StaffInvitationConflictError(_conflict_message(email, user.role))
        if user.is_active and not is_invitation_pending(user):
            raise StaffInvitationConflictError(f"{email} ya forma parte del equipo y puede entrar con su cuenta.")

        if not user.is_active:
            # Colaborador eliminado que se vuelve a invitar: empieza de cero.
            user.is_active = True
            user.deleted_at = None
            user.deleted_by = None
            user.is_email_verified = False
            user.last_active_at = None
            user.hashed_password = get_password_hash(secrets.token_urlsafe(24))
        if full_name:
            user.full_name = full_name
        await user.save()
        return user

    @staticmethod
    async def _new_token(user: User, ip_address: str | None) -> str:
        """Guarda solo el hash del enlace e invalida los anteriores de esta cuenta."""
        raw_token = secrets.token_urlsafe(32)
        now = datetime.now(UTC)
        await AccountToken.find({"user_id": str(user.id), "used_at": None}).update(
            {"$set": {"used_at": now}}
        )
        await AccountToken(
            email=str(user.email),
            token_hash=hashlib.sha256(raw_token.encode("utf-8")).hexdigest(),
            token_type="INVITATION",
            user_id=str(user.id),
            metadata={"full_name": user.full_name or ""},
            expires_at=now + timedelta(hours=settings.EMAIL_VERIFICATION_TOKEN_EXPIRE_HOURS),
            created_by_ip=ip_address,
        ).insert()
        return raw_token
