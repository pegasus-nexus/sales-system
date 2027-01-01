"""Unicidad global de nombres de usuario (todas las empresas, sin distinguir mayúsculas)."""
import re
import secrets
from typing import Any

from beanie import PydanticObjectId

from app.domain.models.user import User


def exact_ci(value: str) -> re.Pattern[str]:
    """Coincidencia exacta sin distinguir mayúsculas."""
    return re.compile(f"^{re.escape(value)}$", re.IGNORECASE)


async def username_taken(username: str, exclude_id: PydanticObjectId | None = None) -> bool:
    """
    True si otra cuenta ya usa ese texto para entrar. Mira también los correos,
    porque el login acepta usuario o correo. Incluye cuentas desactivadas.
    """
    pattern = exact_ci(username)
    query: dict[str, Any] = {"$or": [{"username": pattern}, {"email": pattern}]}
    if exclude_id is not None:
        query["_id"] = {"$ne": exclude_id}
    return await User.find_one(query) is not None


async def unique_username(base: str) -> str:
    """Devuelve `base`, o `base` con un sufijo aleatorio si ya está en uso."""
    candidate = base
    while await username_taken(candidate):
        candidate = f"{base}_{secrets.token_hex(3)}"
    return candidate
