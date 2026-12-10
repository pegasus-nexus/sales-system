"""
Dobles de prueba en memoria para la seguridad de cuentas.

Los modelos de Beanie no se pueden instanciar sin MongoDB, así que los
usuarios, tokens y eventos se representan con objetos simples y el
repositorio guarda todo en listas.
"""

import re
from datetime import UTC, datetime
from types import SimpleNamespace

from app.domain.models.user import UserRole
from app.domain.repositories.account_repository import IAccountRepository
from app.infrastructure.auth import get_password_hash

TENANT_A = "64a00000000000000000000a"
TENANT_B = "64a00000000000000000000b"
SUCURSAL_A1 = "64c0000000000000000000a1"
SUCURSAL_A2 = "64c0000000000000000000a2"

_next_id = [0]


def _new_id() -> str:
    _next_id[0] += 1
    return f"64b{_next_id[0]:021d}"


def make_user(**overrides):
    password = overrides.pop("password", "Clave#123")
    data = {
        "id": _new_id(),
        "username": "juan",
        "email": "juan@example.com",
        "full_name": "Juan Pérez",
        "role": UserRole.CAJERO,
        "tenant_id": TENANT_A,
        "sucursal_id": SUCURSAL_A1,
        "hashed_password": get_password_hash(password),
        "password_history": [],
        "is_email_verified": True,
        "is_active": True,
        "token_version": 0,
        "failed_login_attempts": 0,
        "locked_until": None,
        "invitation_pending": False,
        "password_changed_at": None,
    }
    data.update(overrides)
    return SimpleNamespace(**data)


class FakeToken(SimpleNamespace):
    def __init__(self, **kwargs):
        kwargs.setdefault("id", _new_id())
        kwargs.setdefault("attempts", 0)
        kwargs.setdefault("used_at", None)
        kwargs.setdefault("metadata", {})
        kwargs.setdefault("created_at", datetime.now(UTC))
        super().__init__(**kwargs)

    def is_valid(self) -> bool:
        return self.used_at is None and datetime.now(UTC) < self.expires_at


def fake_user_factory(**kwargs):
    """Sustituye a User(...) dentro del servicio al invitar."""
    defaults = {
        "id": _new_id(),
        "password_history": [],
        "is_active": True,
        "token_version": 0,
        "failed_login_attempts": 0,
        "locked_until": None,
        "password_changed_at": None,
    }
    defaults.update(kwargs)
    return SimpleNamespace(**defaults)


class InMemoryAccountRepository(IAccountRepository):
    def __init__(self, users=None, sucursales=None):
        self.users = list(users or [])
        self.tokens: list[FakeToken] = []
        self.events: list = []
        self.sucursales = sucursales or {SUCURSAL_A1: TENANT_A, SUCURSAL_A2: TENANT_A}
        self.saved_users: list = []

    @staticmethod
    def _eq(a, b) -> bool:
        return bool(a) and bool(b) and a.strip().lower() == b.strip().lower()

    async def get_user(self, user_id):
        return next((u for u in self.users if u.id == user_id), None)

    async def find_users_by_identifier(self, identifier, limit):
        hits = [u for u in self.users if self._eq(u.username, identifier) or self._eq(u.email, identifier)]
        return hits[:limit]

    async def find_users_by_email(self, email, limit):
        return [u for u in self.users if self._eq(u.email, email)][:limit]

    async def email_in_use(self, email, exclude_user_id=None):
        return any(self._eq(u.email, email) and u.id != exclude_user_id for u in self.users)

    async def username_taken(self, username):
        return any(self._eq(u.username, username) for u in self.users)

    async def sucursal_belongs_to_tenant(self, sucursal_id, tenant_id):
        return self.sucursales.get(sucursal_id) == tenant_id

    async def get_tenant_name(self, tenant_id):
        return {TENANT_A: "Taboada", TENANT_B: "Otra Empresa"}.get(tenant_id)

    async def insert_user(self, user):
        self.users.append(user)
        return user

    async def save_user(self, user):
        self.saved_users.append(user)

    async def insert_token(self, token):
        self.tokens.append(token)
        return token

    async def find_token_by_hash(self, token_hash, token_type):
        return next(
            (t for t in self.tokens if t.token_hash == token_hash and t.token_type == token_type), None
        )

    async def find_latest_unused_token(self, user_id, token_type):
        pending = [
            t for t in self.tokens
            if t.user_id == user_id and t.token_type == token_type and t.used_at is None
        ]
        return pending[-1] if pending else None

    async def invalidate_user_tokens(self, user_id, token_type):
        for t in self.tokens:
            if t.user_id == user_id and t.token_type == token_type and t.used_at is None:
                t.used_at = datetime.now(UTC)

    async def save_token(self, token):
        pass

    async def record_login_event(self, event):
        self.events.append(event)

    async def list_login_events(self, tenant_id, user_id, limit):
        hits = [e for e in self.events if e.tenant_id == tenant_id and e.user_id == user_id]
        return list(reversed(hits))[:limit]


def link_token_from(email: dict) -> str:
    match = re.search(r"token=([\w-]+)", email["text"])
    assert match, "El correo no contiene un enlace con token"
    return match.group(1)


def code_from(email: dict) -> str:
    match = re.search(r"\b(\d{6})\b", email["text"])
    assert match, "El correo no contiene un código"
    return match.group(1)
