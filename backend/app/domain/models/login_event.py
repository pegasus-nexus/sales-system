from datetime import UTC, datetime
from typing import ClassVar

from beanie import Document
from pydantic import Field
from pymongo import IndexModel

LOGIN_EVENT_RETENTION_SECONDS = 180 * 24 * 3600  # 180 días


class LoginEvent(Document):
    """
    Registro de cada intento de inicio de sesión (exitoso o no) para la
    pestaña de seguridad de cada usuario y para detectar ataques por cuenta.
    """

    tenant_id: str | None = None
    user_id: str | None = None
    identifier: str  # Lo que se escribió en el login (usuario o correo)
    success: bool
    reason: str | None = None  # "OK", "BAD_PASSWORD", "LOCKED", "AMBIGUOUS", "UNKNOWN"
    ip: str | None = None
    user_agent: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    class Settings:
        name = "login_events"
        indexes: ClassVar[list] = [
            IndexModel([("tenant_id", 1), ("user_id", 1), ("created_at", -1)]),
            IndexModel([("created_at", 1)], expireAfterSeconds=LOGIN_EVENT_RETENTION_SECONDS),
        ]
