import re
from typing import Optional, List, Dict, Any
from datetime import datetime, timezone
from bson import ObjectId
from pymongo.errors import DuplicateKeyError
from app.domain.models.catalogo import CatalogoConfig, CatalogoProducto
from app.domain.models.tenant import Tenant, PlanType, RubroEmpresa
from app.domain.models.user import User, UserRole
from app.infrastructure.usernames import unique_username
from app.domain.repositories.catalogo_repository import (
    ICatalogoConfigRepository,
    ICatalogoProductoRepository,
    ICatalogoAuthRepository,
)


def _doc_to_dict(doc) -> Dict[str, Any]:
    if not doc:
        return {}
    data = doc.model_dump()
    data["id"] = str(doc.id)
    return data


class MongoCatalogoConfigRepository(ICatalogoConfigRepository):
    async def get_by_tenant_id(self, tenant_id: str) -> Optional[Dict[str, Any]]:
        doc = await CatalogoConfig.find_one(
            {"tenant_id": tenant_id, "is_active": {"$ne": False}}
        )
        return _doc_to_dict(doc) if doc else None

    async def get_by_slug(self, slug: str) -> Optional[Dict[str, Any]]:
        clean_slug = slug.strip().lower()
        doc = await CatalogoConfig.find_one(
            {"slug": clean_slug, "is_active": {"$ne": False}}
        ) or await CatalogoConfig.find_one(
            {"previous_slugs": clean_slug, "is_active": {"$ne": False}}
        )
        return _doc_to_dict(doc) if doc else None

    async def create(self, config_data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        config = CatalogoConfig(**config_data)
        try:
            await config.insert()
        except DuplicateKeyError:
            return None
        return _doc_to_dict(config)

    async def update(self, tenant_id: str, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        doc = await CatalogoConfig.find_one({"tenant_id": tenant_id, "is_active": {"$ne": False}})
        if not doc:
            return None
        
        for k, v in updates.items():
            if hasattr(doc, k) and v is not None:
                setattr(doc, k, v)
        doc.updated_at = datetime.now(timezone.utc)
        await doc.save()
        return _doc_to_dict(doc)

    async def is_slug_available(self, slug: str, exclude_tenant_id: Optional[str] = None) -> bool:
        clean_slug = slug.strip().lower()
        # Sin filtrar por is_active: el índice único también cubre los catálogos inactivos
        query: Dict[str, Any] = {"$or": [{"slug": clean_slug}, {"previous_slugs": clean_slug}]}
        if exclude_tenant_id:
            query["tenant_id"] = {"$ne": exclude_tenant_id}
        existing = await CatalogoConfig.find_one(query)
        return existing is None

    async def change_slug(self, tenant_id: str, current_slug: str, new_slug: str) -> Optional[Dict[str, Any]]:
        doc = await CatalogoConfig.find_one(
            {"tenant_id": tenant_id, "slug": current_slug, "is_active": {"$ne": False}}
        )
        if not doc:
            return None
        previous = [s for s in doc.previous_slugs if s not in (current_slug, new_slug)]
        now = datetime.now(timezone.utc)
        try:
            # El filtro por slug actual evita que dos cambios simultáneos se pisen
            result = await CatalogoConfig.get_motor_collection().update_one(
                {"_id": doc.id, "tenant_id": tenant_id, "slug": current_slug},
                {"$set": {
                    "slug": new_slug,
                    "previous_slugs": [*previous, current_slug],
                    "slug_changed_at": now,
                    "updated_at": now,
                }},
            )
        except DuplicateKeyError:
            return None
        return await self.get_by_tenant_id(tenant_id) if result.modified_count else None

    async def list_active(self) -> List[Dict[str, Any]]:
        docs = await CatalogoConfig.find({"is_active": {"$ne": False}}).to_list()
        return [_doc_to_dict(d) for d in docs]


class MongoCatalogoProductoRepository(ICatalogoProductoRepository):
    async def get_by_id(self, product_id: str, tenant_id: str) -> Optional[Dict[str, Any]]:
        if not ObjectId.is_valid(product_id):
            return None
        doc = await CatalogoProducto.find_one({
            "_id": ObjectId(product_id),
            "tenant_id": tenant_id,
            "is_active": {"$ne": False}
        })
        return _doc_to_dict(doc) if doc else None

    async def list_by_tenant(self, tenant_id: str, only_available: bool = False) -> List[Dict[str, Any]]:
        query: Dict[str, Any] = {"tenant_id": tenant_id, "is_active": {"$ne": False}}
        if only_available:
            query["is_available"] = True
        docs = await CatalogoProducto.find(query).sort([("order", 1), ("created_at", -1)]).to_list()
        return [_doc_to_dict(d) for d in docs]

    async def count_by_tenant(self, tenant_id: str) -> int:
        return await CatalogoProducto.find(
            {"tenant_id": tenant_id, "is_active": {"$ne": False}}
        ).count()

    async def count_featured(self, tenant_id: str) -> int:
        return await CatalogoProducto.find(
            {"tenant_id": tenant_id, "is_featured": True, "is_active": {"$ne": False}}
        ).count()

    async def create(self, product_data: Dict[str, Any]) -> Dict[str, Any]:
        product = CatalogoProducto(**product_data)
        await product.insert()
        return _doc_to_dict(product)

    async def update(self, product_id: str, tenant_id: str, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        if not ObjectId.is_valid(product_id):
            return None
        doc = await CatalogoProducto.find_one({
            "_id": ObjectId(product_id),
            "tenant_id": tenant_id,
            "is_active": {"$ne": False}
        })
        if not doc:
            return None

        for k, v in updates.items():
            if hasattr(doc, k) and v is not None:
                setattr(doc, k, v)
        doc.updated_at = datetime.now(timezone.utc)
        await doc.save()
        return _doc_to_dict(doc)

    async def delete(self, product_id: str, tenant_id: str) -> bool:
        if not ObjectId.is_valid(product_id):
            return False
        doc = await CatalogoProducto.find_one({
            "_id": ObjectId(product_id),
            "tenant_id": tenant_id,
            "is_active": {"$ne": False}
        })
        if not doc:
            return False
        
        await doc.soft_delete()
        return True


class MongoCatalogoAuthRepository(ICatalogoAuthRepository):
    async def find_user_by_email(self, email: str) -> Optional[Dict[str, Any]]:
        clean_email = email.strip()
        user = await User.find_one({
            "$or": [
                {"email": re.compile(f"^{re.escape(clean_email)}$", re.IGNORECASE)},
                {"username": re.compile(f"^{re.escape(clean_email)}$", re.IGNORECASE)}
            ],
            "is_active": {"$ne": False}
        })
        return _doc_to_dict(user) if user else None

    async def get_tenant(self, tenant_id: str) -> Optional[Dict[str, Any]]:
        if not ObjectId.is_valid(tenant_id):
            return None
        tenant = await Tenant.find_one({"_id": ObjectId(tenant_id)})
        return _doc_to_dict(tenant) if tenant else None

    async def create_tenant(self, name: str, slug: str) -> Dict[str, Any]:
        tenant = Tenant(
            name=name.strip(),
            slug=slug.strip().lower(),
            plan=PlanType.FREE,
            rubro=RubroEmpresa.RETAIL,
            modulos_activos=["CATALOGO"],
            created_at=datetime.now(timezone.utc)
        )
        await tenant.insert()
        return _doc_to_dict(tenant)

    async def create_user(self, user_data: Dict[str, Any]) -> Dict[str, Any]:
        user = User(
            username=await unique_username(user_data["username"]),
            email=user_data.get("email"),
            hashed_password=user_data["hashed_password"],
            full_name=user_data.get("full_name"),
            role=user_data.get("role", UserRole.CATALOGO_MERCHANT),
            tenant_id=user_data.get("tenant_id"),
            created_at=datetime.now(timezone.utc)
        )
        await user.insert()
        return _doc_to_dict(user)
