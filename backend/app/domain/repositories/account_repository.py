from abc import ABC, abstractmethod

from app.domain.models.account_token import AccountToken
from app.domain.models.login_event import LoginEvent
from app.domain.models.user import User


class IAccountRepository(ABC):
    """
    Contrato de persistencia para la seguridad de cuentas: usuarios, tokens de
    un solo uso (enlaces y códigos) y registro de inicios de sesión.

    Las búsquedas por username o correo son globales a propósito: el login y la
    recuperación de contraseña ocurren antes de saber a qué empresa pertenece
    la persona. Toda operación sobre un usuario ya identificado debe validar su
    tenant_id en la capa de servicio.
    """

    # --- Usuarios -----------------------------------------------------------
    @abstractmethod
    async def get_user(self, user_id: str) -> User | None: ...

    @abstractmethod
    async def find_users_by_identifier(self, identifier: str, limit: int) -> list[User]:
        """Usuarios cuyo username o correo coincide (sin distinguir mayúsculas)."""

    @abstractmethod
    async def find_users_by_email(self, email: str, limit: int) -> list[User]: ...

    @abstractmethod
    async def email_in_use(self, email: str, exclude_user_id: str | None = None) -> bool: ...

    @abstractmethod
    async def username_taken(self, username: str) -> bool: ...

    @abstractmethod
    async def sucursal_belongs_to_tenant(self, sucursal_id: str, tenant_id: str) -> bool: ...

    @abstractmethod
    async def get_tenant_name(self, tenant_id: str | None) -> str | None: ...

    @abstractmethod
    async def insert_user(self, user: User) -> User: ...

    @abstractmethod
    async def save_user(self, user: User) -> None: ...

    # --- Tokens de un solo uso ---------------------------------------------
    @abstractmethod
    async def insert_token(self, token: AccountToken) -> AccountToken: ...

    @abstractmethod
    async def find_token_by_hash(self, token_hash: str, token_type: str) -> AccountToken | None: ...

    @abstractmethod
    async def find_latest_unused_token(self, user_id: str, token_type: str) -> AccountToken | None: ...

    @abstractmethod
    async def invalidate_user_tokens(self, user_id: str, token_type: str) -> None:
        """Marca como usados los tokens pendientes de ese tipo para el usuario."""

    @abstractmethod
    async def save_token(self, token: AccountToken) -> None: ...

    # --- Inicios de sesión --------------------------------------------------
    @abstractmethod
    async def record_login_event(self, event: LoginEvent) -> None: ...

    @abstractmethod
    async def list_login_events(self, tenant_id: str | None, user_id: str, limit: int) -> list[LoginEvent]: ...
