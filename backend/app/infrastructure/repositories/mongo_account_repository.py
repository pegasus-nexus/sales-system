import re
from datetime import UTC, datetime

from beanie import PydanticObjectId

from app.domain.models.account_token import AccountToken
from app.domain.models.login_event import LoginEvent
from app.domain.models.sucursal import Sucursal
from app.domain.models.tenant import Tenant
from app.domain.models.user import User
from app.domain.repositories.account_repository import IAccountRepository


def _exact_ci(value: str) -> re.Pattern:
    """Coincidencia exacta sin distinguir mayúsculas, con el valor escapado."""
    return re.compile(f"^{re.escape(value.strip())}$", re.IGNORECASE)


class MongoAccountRepository(IAccountRepository):
    async def get_user(self, user_id: str) -> User | None:
        if not user_id or not PydanticObjectId.is_valid(user_id):
            return None
        return await User.get(PydanticObjectId(user_id))

    async def find_users_by_identifier(self, identifier: str, limit: int) -> list[User]:
        pattern = _exact_ci(identifier)
        return await User.find(
            {"$or": [{"username": pattern}, {"email": pattern}]}
        ).limit(limit).to_list()

    async def find_users_by_email(self, email: str, limit: int) -> list[User]:
        return await User.find({"email": _exact_ci(email)}).limit(limit).to_list()

    async def email_in_use(self, email: str, exclude_user_id: str | None = None) -> bool:
        query: dict = {"email": _exact_ci(email)}
        if exclude_user_id and PydanticObjectId.is_valid(exclude_user_id):
            query["_id"] = {"$ne": PydanticObjectId(exclude_user_id)}
        return await User.find_one(query) is not None

    async def username_taken(self, username: str) -> bool:
        return await User.find_one({"username": _exact_ci(username)}) is not None

    async def sucursal_belongs_to_tenant(self, sucursal_id: str, tenant_id: str) -> bool:
        if not PydanticObjectId.is_valid(sucursal_id):
            return False
        sucursal = await Sucursal.find_one(
            {"_id": PydanticObjectId(sucursal_id), "tenant_id": tenant_id}
        )
        return sucursal is not None

    async def get_tenant_name(self, tenant_id: str | None) -> str | None:
        if not tenant_id or not PydanticObjectId.is_valid(tenant_id):
            return None
        tenant = await Tenant.get(PydanticObjectId(tenant_id))
        return tenant.name if tenant else None

    async def insert_user(self, user: User) -> User:
        await user.insert()
        return user

    async def save_user(self, user: User) -> None:
        await user.save()

    async def insert_token(self, token: AccountToken) -> AccountToken:
        await token.insert()
        return token

    async def find_token_by_hash(self, token_hash: str, token_type: str) -> AccountToken | None:
        return await AccountToken.find_one({"token_hash": token_hash, "token_type": token_type})

    async def find_latest_unused_token(self, user_id: str, token_type: str) -> AccountToken | None:
        tokens = await AccountToken.find(
            {"user_id": user_id, "token_type": token_type, "used_at": None}
        ).sort("-created_at").limit(1).to_list()
        return tokens[0] if tokens else None

    async def invalidate_user_tokens(self, user_id: str, token_type: str) -> None:
        await AccountToken.find(
            {"user_id": user_id, "token_type": token_type, "used_at": None}
        ).update({"$set": {"used_at": datetime.now(UTC)}})

    async def save_token(self, token: AccountToken) -> None:
        await token.save()

    async def record_login_event(self, event: LoginEvent) -> None:
        await event.insert()

    async def list_login_events(self, tenant_id: str | None, user_id: str, limit: int) -> list[LoginEvent]:
        return await LoginEvent.find(
            {"tenant_id": tenant_id, "user_id": user_id}
        ).sort("-created_at").limit(limit).to_list()
