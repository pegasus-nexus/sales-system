"""
Autenticación con usuario/correo y contraseña.

- El username y el correo solo son únicos dentro de una empresa: se prueban
  todas las cuentas que coinciden y solo entra la que tiene esa contraseña.
- Bloqueo temporal por cuenta tras varios intentos fallidos (el límite por IP
  del endpoint no frena un ataque distribuido contra una sola cuenta).
- Cada intento queda registrado en LoginEvent.
"""

import logging
import secrets
from datetime import timedelta

from fastapi import HTTPException, status

from app.application.services.account_policy import as_aware, now_utc
from app.domain.models.login_event import LoginEvent
from app.domain.models.user import User
from app.domain.repositories.account_repository import IAccountRepository
from app.infrastructure.auth import get_password_hash, verify_password
from app.infrastructure.core.config import settings

logger = logging.getLogger(__name__)

# Tope de cuentas a probar por intento (acota el costo de bcrypt).
MAX_LOGIN_CANDIDATES = 5

# Hash real de una contraseña aleatoria: se evalúa cuando no hay candidatos
# para que el tiempo de respuesta no revele si el usuario existe.
DUMMY_HASH = get_password_hash(secrets.token_urlsafe(16))


def is_locked(user: User) -> bool:
    locked_until = as_aware(user.locked_until)
    return locked_until is not None and locked_until > now_utc()


class LoginService:
    def __init__(self, repo: IAccountRepository):
        self.repo = repo

    async def authenticate(
        self,
        identifier: str,
        password: str,
        ip: str | None = None,
        user_agent: str | None = None,
    ) -> User:
        identifier = (identifier or "").strip()
        candidates = await self.repo.find_users_by_identifier(identifier, MAX_LOGIN_CANDIDATES)
        unlocked = [u for u in candidates if not is_locked(u)]

        if not unlocked:
            verify_password(password, DUMMY_HASH)
        matches = [u for u in unlocked if verify_password(password, u.hashed_password)]

        if len(matches) == 1:
            user = matches[0]
            if user.failed_login_attempts or user.locked_until:
                user.failed_login_attempts = 0
                user.locked_until = None
                await self.repo.save_user(user)
            await self._record(identifier, user, True, "OK", ip, user_agent)
            return user

        if len(matches) > 1:
            for user in matches:
                await self._record(identifier, user, False, "AMBIGUOUS", ip, user_agent)
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "Hay más de una cuenta con estos datos. Ingresa con tu nombre de usuario.",
            )

        for user in unlocked:
            await self._register_failure(user)
            await self._record(identifier, user, False, "BAD_PASSWORD", ip, user_agent)

        locked = [u for u in candidates if is_locked(u)]
        if locked:
            for user in locked:
                await self._record(identifier, user, False, "LOCKED", ip, user_agent)
            raise HTTPException(
                status.HTTP_423_LOCKED,
                f"Demasiados intentos fallidos. Espera {settings.LOGIN_LOCKOUT_MINUTES} minutos "
                "o restablece tu contraseña.",
            )

        if not candidates:
            await self._record(identifier, None, False, "UNKNOWN", ip, user_agent)
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    async def _register_failure(self, user: User) -> None:
        user.failed_login_attempts = (user.failed_login_attempts or 0) + 1
        if user.failed_login_attempts >= settings.LOGIN_MAX_FAILED_ATTEMPTS:
            user.locked_until = now_utc() + timedelta(minutes=settings.LOGIN_LOCKOUT_MINUTES)
            user.failed_login_attempts = 0
        await self.repo.save_user(user)

    async def _record(
        self,
        identifier: str,
        user: User | None,
        success: bool,
        reason: str,
        ip: str | None,
        user_agent: str | None,
    ) -> None:
        try:
            await self.repo.record_login_event(
                LoginEvent(
                    tenant_id=user.tenant_id if user else None,
                    user_id=str(user.id) if user else None,
                    identifier=identifier[:120],
                    success=success,
                    reason=reason,
                    ip=ip,
                    user_agent=(user_agent or "")[:300] or None,
                )
            )
        except Exception:
            # El registro de auditoría no debe impedir ni permitir un login.
            logger.exception("[LoginService] No se pudo registrar el intento de login")
