import re
import secrets
import unicodedata
from typing import Optional, List, Dict, Any
from datetime import datetime, timedelta, timezone
from fastapi import HTTPException, status
from google.oauth2 import id_token
from google.auth.transport import requests as google_requests

from app.domain.repositories.catalogo_repository import (
    ICatalogoConfigRepository,
    ICatalogoProductoRepository,
    ICatalogoAuthRepository,
)
from app.domain.schemas.catalogo import (
    CatalogoRegisterRequest,
    CatalogoGoogleAuthRequest,
    CatalogoAuthResponse,
    CatalogoConfigUpdate,
    CatalogoConfigOut,
    CatalogoSlugCheckOut,
    CatalogoProductoCreate,
    CatalogoProductoUpdate,
    CatalogoProductoOut,
    PublicCatalogoResponse,
)
from app.infrastructure.auth import (
    create_access_token,
    get_password_hash,
    ACCESS_TOKEN_EXPIRE_MINUTES,
)
from app.domain.models.tenant import PlanType
from app.domain.models.user import UserRole
from app.infrastructure.core.config import settings


# Límites del plan gratuito. Los planes de pago no tienen estos topes.
FREE_MAX_PRODUCTS = 50
FREE_MAX_IMAGE_MB = 5
FREE_SLUG_CHANGE_DAYS = 30

# Productos fijados al inicio del catálogo, en todos los planes
MAX_FEATURED_PRODUCTS = 3

SLUG_MIN_LENGTH = 3
SLUG_MAX_LENGTH = 60


def normalize_catalog_phone(phone: Optional[str]) -> str:
    """Normaliza un número de WhatsApp asegurando prefijo internacional (por defecto +591 en Bolivia)."""
    if not phone:
        return ""
    digits = re.sub(r"\D", "", phone)
    if not digits:
        return ""
    if len(digits) == 8 and digits[0] in ("6", "7"):
        return f"+591{digits}"
    return f"+{digits}" if not phone.strip().startswith("+") else phone.strip()


def slugify(text: str) -> str:
    """Convierte texto en un slug limpio y seguro para URL."""
    clean = unicodedata.normalize('NFKD', text).encode('ascii', 'ignore').decode('utf-8').lower()
    clean = re.sub(r'[^a-z0-9]+', '-', clean).strip('-')
    return clean or "catalogo"


class CatalogoService:
    def __init__(
        self,
        config_repo: ICatalogoConfigRepository,
        producto_repo: ICatalogoProductoRepository,
        auth_repo: ICatalogoAuthRepository,
    ):
        self.config_repo = config_repo
        self.producto_repo = producto_repo
        self.auth_repo = auth_repo

    async def _generate_unique_slug(self, base_name: str, preferred_slug: Optional[str] = None) -> str:
        candidate = slugify(preferred_slug) if preferred_slug else slugify(base_name)
        if len(candidate) < 3:
            candidate = f"cat-{candidate}"
        
        if await self.config_repo.is_slug_available(candidate):
            return candidate

        for _ in range(10):
            suffix = secrets.token_hex(2)
            trial = f"{candidate}-{suffix}"
            if await self.config_repo.is_slug_available(trial):
                return trial
        return f"{candidate}-{secrets.token_hex(4)}"

    async def _create_config(self, config_data: Dict[str, Any]) -> Dict[str, Any]:
        """Crea el catálogo; si otro tomó el enlace en ese instante, prueba con uno parecido."""
        base = config_data["slug"]
        for _ in range(5):
            config = await self.config_repo.create(config_data)
            if config:
                return config
            # Otra petición del mismo comercio pudo crearlo primero
            existing = await self.config_repo.get_by_tenant_id(config_data["tenant_id"])
            if existing:
                return existing
            config_data = {**config_data, "slug": f"{base}-{secrets.token_hex(4)}"}
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No se pudo reservar un enlace para tu catálogo. Inténtalo de nuevo."
        )

    async def register_merchant(self, req: CatalogoRegisterRequest) -> CatalogoAuthResponse:
        existing_user = await self.auth_repo.find_user_by_email(req.email)
        if existing_user:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="El correo electrónico ya se encuentra registrado en la plataforma."
            )

        slug = await self._generate_unique_slug(req.company_name, req.slug)

        tenant = await self.auth_repo.create_tenant(name=req.company_name, slug=slug)
        tenant_id = tenant["id"]

        user_data = {
            "username": req.email.strip().lower(),
            "email": req.email.strip().lower(),
            "hashed_password": get_password_hash(req.password),
            "full_name": f"{req.first_name.strip()} {req.last_name.strip()}",
            "role": UserRole.CATALOGO_MERCHANT.value,
            "tenant_id": tenant_id,
        }
        user = await self.auth_repo.create_user(user_data)

        config_data = {
            "tenant_id": tenant_id,
            "business_name": req.company_name.strip(),
            "slug": slug,
            "whatsapp_number": normalize_catalog_phone(req.whatsapp),
            "primary_color": "#4f46e5",
            "secondary_color": "#06b6d4",
            "currency_symbol": "Bs.",
            "is_active": True,
        }
        slug = (await self._create_config(config_data))["slug"]

        expires = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
        token = create_access_token(
            data={
                "sub": user["username"],
                "role": user["role"],
                "tenant_id": tenant_id,
                "sucursal_id": None
            },
            expires_delta=expires
        )

        return CatalogoAuthResponse(
            access_token=token,
            user_id=user["id"],
            full_name=user.get("full_name", req.company_name),
            email=user["email"],
            tenant_id=tenant_id,
            slug=slug,
            business_name=req.company_name
        )

    async def google_auth_merchant(self, req: CatalogoGoogleAuthRequest) -> CatalogoAuthResponse:
        try:
            google_client_id = getattr(settings, "GOOGLE_CLIENT_ID", None) or "32112312994-ddleo20g3kjtbrjo6s12uetv5iibujfn.apps.googleusercontent.com"
            id_info = id_token.verify_oauth2_token(
                req.credential,
                google_requests.Request(),
                google_client_id if google_client_id else None
            )
        except Exception as e:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Token de Google inválido o expirado: {str(e)}"
            )

        email = id_info.get("email")
        if not email:
            raise HTTPException(status_code=400, detail="El token de Google no contiene un correo válido.")

        given_name = id_info.get("given_name", "")
        family_name = id_info.get("family_name", "")
        full_name = id_info.get("name", f"{given_name} {family_name}").strip()
        picture = id_info.get("picture")

        existing_user = await self.auth_repo.find_user_by_email(email)
        if existing_user:
            tenant_id = existing_user.get("tenant_id")
            config = await self.config_repo.get_by_tenant_id(tenant_id) if tenant_id else None
            slug = config.get("slug", "") if config else ""
            b_name = config.get("business_name", full_name) if config else full_name

            expires = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
            token = create_access_token(
                data={
                    "sub": existing_user["username"],
                    "role": existing_user.get("role", UserRole.CATALOGO_MERCHANT.value),
                    "tenant_id": tenant_id,
                    "sucursal_id": existing_user.get("sucursal_id")
                },
                expires_delta=expires
            )
            return CatalogoAuthResponse(
                access_token=token,
                user_id=existing_user["id"],
                full_name=existing_user.get("full_name", full_name),
                email=existing_user.get("email", email),
                tenant_id=tenant_id or "",
                slug=slug,
                business_name=b_name
            )

        company_name = req.company_name or f"Catálogo de {given_name or full_name}"
        slug = await self._generate_unique_slug(company_name)

        tenant = await self.auth_repo.create_tenant(name=company_name, slug=slug)
        tenant_id = tenant["id"]

        dummy_password = secrets.token_urlsafe(24)
        user_data = {
            "username": email.strip().lower(),
            "email": email.strip().lower(),
            "hashed_password": get_password_hash(dummy_password),
            "full_name": full_name,
            "role": UserRole.CATALOGO_MERCHANT.value,
            "tenant_id": tenant_id,
        }
        user = await self.auth_repo.create_user(user_data)

        config_data = {
            "tenant_id": tenant_id,
            "business_name": company_name.strip(),
            "slug": slug,
            "logo_url": picture,
            "whatsapp_number": req.whatsapp.strip() if req.whatsapp else "",
            "primary_color": "#4f46e5",
            "secondary_color": "#06b6d4",
            "currency_symbol": "Bs.",
            "is_active": True,
        }
        slug = (await self._create_config(config_data))["slug"]

        expires = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
        token = create_access_token(
            data={
                "sub": user["username"],
                "role": user["role"],
                "tenant_id": tenant_id,
                "sucursal_id": None
            },
            expires_delta=expires
        )
        return CatalogoAuthResponse(
            access_token=token,
            user_id=user["id"],
            full_name=user.get("full_name", full_name),
            email=user["email"],
            tenant_id=tenant_id,
            slug=slug,
            business_name=company_name
        )

    async def get_tenant_config(self, tenant_id: str) -> CatalogoConfigOut:
        config = await self.config_repo.get_by_tenant_id(tenant_id)
        if not config:
            # Auto-inicializar configuración si el tenant aún no tiene
            config = await self._create_config({
                "tenant_id": tenant_id,
                "business_name": "Mi Catálogo Digital",
                # Fijo por comercio: así el índice único impide duplicar su catálogo. Va el id completo
                # porque sus primeros caracteres son la fecha y se repiten entre comercios
                "slug": f"cat-{tenant_id}",
                "primary_color": "#4f46e5",
                "secondary_color": "#06b6d4",
                "currency_symbol": "Bs.",
                "is_active": True
            })
        return await self._owner_config(config)

    async def _slug_change_available_at(self, config: Dict[str, Any]) -> Optional[datetime]:
        """Fecha desde la que se puede volver a cambiar el enlace, o None si ya se puede."""
        changed_at = config.get("slug_changed_at")
        if not changed_at or not await self._is_free_plan(config["tenant_id"]):
            return None
        if changed_at.tzinfo is None:
            changed_at = changed_at.replace(tzinfo=timezone.utc)
        available_at = changed_at + timedelta(days=FREE_SLUG_CHANGE_DAYS)
        return available_at if available_at > datetime.now(timezone.utc) else None

    async def _owner_config(self, config: Dict[str, Any]) -> CatalogoConfigOut:
        return CatalogoConfigOut(
            **config, slug_change_available_at=await self._slug_change_available_at(config)
        )

    async def check_slug(self, tenant_id: str, text: str) -> CatalogoSlugCheckOut:
        """Normaliza el texto como enlace y, si está ocupado, propone uno libre."""
        slug = slugify(text)[:SLUG_MAX_LENGTH].strip("-")
        if len(slug) < SLUG_MIN_LENGTH:
            slug = f"cat-{slug}"
        if await self.config_repo.is_slug_available(slug, exclude_tenant_id=tenant_id):
            return CatalogoSlugCheckOut(slug=slug, available=True)

        base = slug[:SLUG_MAX_LENGTH - 5].strip("-")
        candidates = [f"{base}-{n}" for n in range(2, 10)] + [f"{base}-{secrets.token_hex(2)}"]
        for candidate in candidates:
            if await self.config_repo.is_slug_available(candidate, exclude_tenant_id=tenant_id):
                return CatalogoSlugCheckOut(slug=slug, available=False, suggestion=candidate)
        return CatalogoSlugCheckOut(slug=slug, available=False)

    async def change_slug(self, tenant_id: str, text: str) -> CatalogoConfigOut:
        """Cambia el enlace público. El anterior sigue funcionando y queda reservado."""
        config = await self.config_repo.get_by_tenant_id(tenant_id)
        if not config:
            raise HTTPException(status_code=404, detail="Configuración no encontrada.")

        check = await self.check_slug(tenant_id, text)
        if check.slug == config["slug"]:
            return await self._owner_config(config)

        available_at = await self._slug_change_available_at(config)
        if available_at:
            days = max(1, (available_at - datetime.now(timezone.utc)).days + 1)
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    f"El plan gratuito permite cambiar el enlace una vez cada {FREE_SLUG_CHANGE_DAYS} días. "
                    f"Podrás cambiarlo en {days} {'día' if days == 1 else 'días'}."
                )
            )

        updated = None
        if check.available:
            updated = await self.config_repo.change_slug(tenant_id, config["slug"], check.slug)
        if not updated:
            hint = f" Prueba con '{check.suggestion}'." if check.suggestion else ""
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"El enlace '{check.slug}' ya está en uso.{hint}"
            )
        return await self._owner_config(updated)

    async def update_tenant_config(self, tenant_id: str, updates: CatalogoConfigUpdate) -> CatalogoConfigOut:
        dump = updates.model_dump(exclude_unset=True)
        if "whatsapp_number" in dump:
            dump["whatsapp_number"] = normalize_catalog_phone(dump["whatsapp_number"])
        
        # El enlace solo cambia por change_slug, que conserva el anterior y aplica el límite
        dump.pop("slug", None)

        updated = await self.config_repo.update(tenant_id, dump)
        if not updated:
            raise HTTPException(status_code=404, detail="Configuración no encontrada.")
        return await self._owner_config(updated)

    async def get_public_catalog(self, slug: str) -> PublicCatalogoResponse:
        config = await self.config_repo.get_by_slug(slug)
        if not config or not config.get("is_active", True):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="El catálogo solicitado no existe o no está activo."
            )
        tenant_id = config["tenant_id"]
        tenant = await self.auth_repo.get_tenant(tenant_id)
        if tenant and tenant.get("is_active") is False:
            # Empresa archivada: mismo mensaje que un catálogo inexistente
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="El catálogo solicitado no existe o no está activo."
            )
        products_raw = await self.producto_repo.list_by_tenant(tenant_id, only_available=True)
        products = self._pin_featured([CatalogoProductoOut(**p) for p in products_raw])

        categories_set = {p.category for p in products if p.category}
        categories = sorted(list(categories_set))
        if "General" not in categories and categories:
            pass

        return PublicCatalogoResponse(
            config=CatalogoConfigOut(**config),
            products=products,
            categories=categories
        )

    async def list_products(self, tenant_id: str) -> List[CatalogoProductoOut]:
        raw = await self.producto_repo.list_by_tenant(tenant_id, only_available=False)
        # sorted es estable: dentro de cada grupo se mantiene el orden del repositorio
        return sorted((CatalogoProductoOut(**p) for p in raw), key=lambda p: not p.is_featured)

    @staticmethod
    def _pin_featured(products: List[CatalogoProductoOut]) -> List[CatalogoProductoOut]:
        """Fija los destacados al inicio. Si hay de más (previos al límite), el resto va como normal."""
        pinned = [p for p in products if p.is_featured][:MAX_FEATURED_PRODUCTS]
        pinned_ids = {p.id for p in pinned}
        rest = [p for p in products if p.id not in pinned_ids]
        return pinned + [p.model_copy(update={"is_featured": False}) for p in rest]

    async def _ensure_can_feature(self, tenant_id: str) -> None:
        if await self.producto_repo.count_featured(tenant_id) >= MAX_FEATURED_PRODUCTS:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Ya tienes {MAX_FEATURED_PRODUCTS} productos destacados. Quita uno para destacar este."
            )

    async def list_all_catalogs(self) -> List[Dict[str, Any]]:
        """Resumen global de catálogos para el superadmin."""
        result = []
        for c in await self.config_repo.list_active():
            created_at = c.get("created_at")
            result.append({
                "tenant_id": c["tenant_id"],
                "business_name": c["business_name"],
                "slug": c["slug"],
                "whatsapp_number": c["whatsapp_number"],
                "products_count": await self.producto_repo.count_by_tenant(c["tenant_id"]),
                "logo_url": c["logo_url"],
                "primary_color": c["primary_color"],
                "is_active": c["is_active"],
                "created_at": created_at.isoformat() if created_at else None,
            })
        return result

    async def _is_free_plan(self, tenant_id: Optional[str]) -> bool:
        tenant = await self.auth_repo.get_tenant(tenant_id) if tenant_id else None
        return bool(tenant and tenant.get("plan") == PlanType.FREE)

    async def validate_image_size(self, tenant_id: Optional[str], size_bytes: int) -> None:
        """Rechaza imágenes que superan el tope del plan gratuito."""
        if size_bytes <= FREE_MAX_IMAGE_MB * 1024 * 1024:
            return
        if await self._is_free_plan(tenant_id):
            raise HTTPException(
                status_code=413,
                detail=f"La imagen supera el máximo de {FREE_MAX_IMAGE_MB} MB del plan gratuito. Usa una más liviana."
            )

    async def create_product(self, tenant_id: str, data: CatalogoProductoCreate) -> CatalogoProductoOut:
        if (
            await self._is_free_plan(tenant_id)
            and await self.producto_repo.count_by_tenant(tenant_id) >= FREE_MAX_PRODUCTS
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"El plan gratuito permite un máximo de {FREE_MAX_PRODUCTS} productos. Elimina alguno o mejora tu plan para agregar más."
            )
        if data.is_featured:
            await self._ensure_can_feature(tenant_id)
        doc_data = data.model_dump()
        doc_data["tenant_id"] = tenant_id
        created = await self.producto_repo.create(doc_data)
        return CatalogoProductoOut(**created)

    async def update_product(self, tenant_id: str, product_id: str, data: CatalogoProductoUpdate) -> CatalogoProductoOut:
        updates = data.model_dump(exclude_unset=True)
        if updates.get("is_featured"):
            current = await self.producto_repo.get_by_id(product_id, tenant_id)
            # Editar uno que ya está destacado no consume otro lugar
            if current and not current.get("is_featured"):
                await self._ensure_can_feature(tenant_id)
        updated = await self.producto_repo.update(product_id, tenant_id, updates)
        if not updated:
            raise HTTPException(status_code=404, detail="Producto no encontrado o no pertenece al negocio.")
        return CatalogoProductoOut(**updated)

    async def delete_product(self, tenant_id: str, product_id: str) -> Dict[str, Any]:
        success = await self.producto_repo.delete(product_id, tenant_id)
        if not success:
            raise HTTPException(status_code=404, detail="Producto no encontrado o no pertenece al negocio.")
        return {"success": True, "message": "Producto eliminado exitosamente del catálogo."}
