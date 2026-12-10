"""
Reglas compartidas de gestión de cuentas: quién puede administrar a quién y
cómo se aplica una contraseña nueva de forma segura.
"""

import hashlib
import hmac
import secrets
from datetime import UTC, datetime

from fastapi import HTTPException, status

from app.application.services.account_activation_service import (
    validate_password_complexity,
    validate_password_not_repeated,
)
from app.domain.models.user import User, UserRole
from app.infrastructure.auth import SECRET_KEY, get_password_hash

SUPERADMIN_ROLES = {UserRole.SUPERADMIN, UserRole.SUPERADMIN_STAFF}
MANAGER_ROLES = {UserRole.SUPERADMIN, UserRole.ADMIN_MATRIZ, UserRole.ADMIN_SUCURSAL}
BRANCH_STAFF_ROLES = {UserRole.CAJERO, UserRole.VENDEDOR, UserRole.FACTURADOR, UserRole.SUPERVISOR}

# Roles que cada administrador puede asignar al invitar.
INVITABLE_ROLES = {
    UserRole.ADMIN_MATRIZ: BRANCH_STAFF_ROLES | {UserRole.ADMIN_SUCURSAL},
    UserRole.ADMIN_SUCURSAL: BRANCH_STAFF_ROLES,
}

PASSWORD_HISTORY_SIZE = 5


def now_utc() -> datetime:
    return datetime.now(UTC)


def as_aware(value: datetime | None) -> datetime | None:
    """Mongo devuelve fechas sin zona horaria; se interpretan como UTC."""
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=UTC)


# --- Tokens y códigos --------------------------------------------------------


def new_link_token() -> tuple[str, str]:
    """(token en claro para el enlace, hash SHA-256 que se guarda)."""
    raw = secrets.token_urlsafe(32)
    return raw, hash_link_token(raw)


def hash_link_token(raw: str) -> str:
    return hashlib.sha256(raw.strip().encode("utf-8")).hexdigest()


def new_email_code() -> str:
    return f"{secrets.randbelow(10**6):06d}"


def hash_email_code(user_id: str, code: str) -> str:
    """
    HMAC con la llave del servidor: un código de 6 dígitos tiene solo un millón
    de valores, así que un SHA-256 simple se revertiría por fuerza bruta si la
    base se filtrara.
    """
    message = f"{user_id}:{code.strip()}".encode()
    return hmac.new(SECRET_KEY.encode("utf-8"), message, hashlib.sha256).hexdigest()


def codes_match(expected_hash: str, user_id: str, code: str) -> bool:
    return hmac.compare_digest(expected_hash, hash_email_code(user_id, code))


# --- Contraseñas y sesiones ---------------------------------------------------


def apply_new_password(user: User, password: str) -> None:
    """
    Valida y aplica una contraseña nueva. Sube token_version, con lo que se
    cierran todas las sesiones abiertas del usuario. No guarda: el llamador
    persiste el usuario.
    """
    validate_password_complexity(password)
    validate_password_not_repeated(
        new_password=password,
        current_hashed=user.hashed_password,
        history_hashes=user.password_history,
    )
    if user.hashed_password and not user.invitation_pending:
        history = list(user.password_history or [])
        history.append(user.hashed_password)
        user.password_history = history[-PASSWORD_HISTORY_SIZE:]

    user.hashed_password = get_password_hash(password)
    user.password_changed_at = now_utc()
    user.invitation_pending = False
    user.failed_login_attempts = 0
    user.locked_until = None
    revoke_sessions(user)


def revoke_sessions(user: User) -> None:
    user.token_version = (user.token_version or 0) + 1


def unusable_password_hash() -> str:
    """Hash de una contraseña aleatoria que nadie conoce (cuentas por invitación)."""
    return get_password_hash(secrets.token_urlsafe(32))


# --- Permisos ----------------------------------------------------------------


def assert_can_manage(actor: User, target: User) -> None:
    """
    Un administrador solo gestiona usuarios de su empresa; un admin de sucursal
    solo al personal de su sucursal. Nadie fuera de la plataforma toca a un
    superadministrador.
    """
    if actor.role not in MANAGER_ROLES:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "No tienes permisos para gestionar usuarios.")

    if actor.role != UserRole.SUPERADMIN and target.tenant_id != actor.tenant_id:
        # 404 y no 403: no se revela que el usuario existe en otra empresa.
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Usuario no encontrado.")

    if target.role in SUPERADMIN_ROLES and actor.role != UserRole.SUPERADMIN:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "No puedes gestionar a un superadministrador.")

    if actor.role == UserRole.ADMIN_SUCURSAL:
        if target.role not in BRANCH_STAFF_ROLES or target.sucursal_id != actor.sucursal_id:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                "Solo puedes gestionar al personal de tu sucursal.",
            )
