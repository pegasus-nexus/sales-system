import re

from beanie import PydanticObjectId
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel, Field, field_validator

from app.application.services.account_activation_service import AccountActivationService
from app.application.services.account_security_service import AccountSecurityService
from app.application.services.login_service import LoginService
from app.domain.models.tenant import Tenant
from app.domain.models.user import USER_PRIVATE_FIELDS, User, UserRole
from app.domain.schemas.auth import (
    CompleteActivationInput,
    CompleteActivationResponse,
    RequestActivationInput,
    VerifyTokenResponse,
)
from app.infrastructure.auth import (
    create_access_token_for_user,
    get_current_active_user,
)
from app.infrastructure.core.config import settings
from app.infrastructure.core.rate_limit import limiter
from app.infrastructure.repositories.mongo_account_repository import (
    MongoAccountRepository,
)

router = APIRouter()

def get_login_service() -> LoginService:
    return LoginService(MongoAccountRepository())


def get_account_security_service() -> AccountSecurityService:
    return AccountSecurityService(MongoAccountRepository())


@router.post("/token")
@limiter.limit("5/minute")
async def login_for_access_token(
    request: Request,
    form_data: OAuth2PasswordRequestForm = Depends(),
    login_service: LoginService = Depends(get_login_service),
):
    user = await login_service.authenticate(
        identifier=form_data.username,
        password=form_data.password,
        ip=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )
    access_token = create_access_token_for_user(user)
    return {"access_token": access_token, "token_type": "bearer", "role": user.role}

@router.get("/users/me")
async def read_users_me(current_user: User = Depends(get_current_active_user)):
    user_dict = current_user.model_dump(exclude=USER_PRIVATE_FIELDS)
    if current_user.tenant_id:
        from beanie import PydanticObjectId

        from app.domain.models.tenant import Tenant
        try:
            tenant = await Tenant.get(PydanticObjectId(current_user.tenant_id))
            if tenant:
                user_dict["configuracion"] = tenant.configuracion
                user_dict["rubro"] = tenant.rubro.value
                user_dict["modulos_activos"] = tenant.modulos_activos
            else:
                user_dict["configuracion"] = {}
                user_dict["rubro"] = "RETAIL"
                user_dict["modulos_activos"] = ["INVENTARIO", "POS", "KARDEX"]
        except Exception:
            user_dict["configuracion"] = {}
            user_dict["rubro"] = "RETAIL"
            user_dict["modulos_activos"] = ["INVENTARIO", "POS", "KARDEX"]
    else:
        user_dict["configuracion"] = {}
        user_dict["rubro"] = "RETAIL"
        user_dict["modulos_activos"] = ["INVENTARIO", "POS", "KARDEX"]

    # Enrich sucursal_nombre if available
    if current_user.sucursal_id:
        from app.domain.models.sucursal import Sucursal
        try:
            suc = await Sucursal.get(PydanticObjectId(current_user.sucursal_id)) if PydanticObjectId.is_valid(current_user.sucursal_id) else None
            if not suc:
                suc = await Sucursal.find_one(Sucursal.id == current_user.sucursal_id)
            if suc:
                user_dict["sucursal_nombre"] = suc.nombre
        except Exception:
            pass

    # Asegurar que el ID sea string
    user_dict["id"] = str(current_user.id)
    user_dict["_id"] = str(current_user.id)
    return user_dict

@router.post("/impersonate/{tenant_id}")
async def impersonate_tenant(tenant_id: str, current_user: User = Depends(get_current_active_user)):
    """[SUPERADMIN] Logs in as the ADMIN or CATALOGO_MERCHANT of the target tenant without password."""
    if current_user.role not in [UserRole.SUPERADMIN, UserRole.SUPERADMIN_STAFF]:
        raise HTTPException(status_code=403, detail="Not authorized")

    admin_user = await User.find_one({"tenant_id": tenant_id, "role": UserRole.ADMIN_MATRIZ})
    if not admin_user:
        admin_user = await User.find_one({"tenant_id": tenant_id, "role": "ADMIN"})
        if not admin_user:
            admin_user = await User.find_one({"tenant_id": tenant_id, "role": UserRole.CATALOGO_MERCHANT})
            if not admin_user:
                admin_user = await User.find_one({"tenant_id": tenant_id, "is_active": {"$ne": False}})
                if not admin_user:
                    raise HTTPException(status_code=404, detail="No se encontró un usuario administrador para esta empresa")

    access_token = create_access_token_for_user(admin_user)

    tenant = await Tenant.get(PydanticObjectId(tenant_id)) if PydanticObjectId.is_valid(tenant_id) else None
    if not tenant:
        tenant = await Tenant.find_one({"tenant_id": tenant_id})

    is_catalog_only = (
        admin_user.role == UserRole.CATALOGO_MERCHANT or
        (tenant and tenant.modulos_activos == ["CATALOGO"])
    )
    redirect_to = "/catalogo/admin" if is_catalog_only else "/dashboard"

    return {
        "access_token": access_token,
        "token_type": "bearer",
        "role": admin_user.role,
        "redirect_to": redirect_to
    }

@router.post("/impersonate/user/{user_id}")
async def impersonate_user(user_id: str, current_user: User = Depends(get_current_active_user)):
    """[ADMIN_MATRIZ / SUPERADMIN] Logs in as a specific user within the tenant with strict hierarchy controls."""
    if current_user.role not in [UserRole.SUPERADMIN, UserRole.SUPERADMIN_STAFF, UserRole.ADMIN_MATRIZ, UserRole.ADMIN_SUCURSAL]:
        raise HTTPException(status_code=403, detail="No autorizado para suplantar usuarios")

    target_user = await User.get(PydanticObjectId(user_id))
    if not target_user:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")

    # Aislamiento de Tenant
    if current_user.role not in [UserRole.SUPERADMIN, UserRole.SUPERADMIN_STAFF] and target_user.tenant_id != current_user.tenant_id:
        raise HTTPException(status_code=403, detail="No puedes suplantar usuarios de otra empresa")

    # Jerarquía estricta contra escalación de privilegios
    if current_user.role not in [UserRole.SUPERADMIN, UserRole.SUPERADMIN_STAFF]:
        if target_user.role in [UserRole.SUPERADMIN, UserRole.SUPERADMIN_STAFF]:
            raise HTTPException(status_code=403, detail="No puedes suplantar a un superadministrador")

        if current_user.role == UserRole.ADMIN_SUCURSAL:
            if target_user.role in [UserRole.ADMIN_MATRIZ, UserRole.ADMIN, UserRole.ADMIN_SUCURSAL]:
                raise HTTPException(status_code=403, detail="Un administrador de sucursal no puede suplantar directivos ni administradores")
            if target_user.sucursal_id != current_user.sucursal_id:
                raise HTTPException(status_code=403, detail="Solo puedes suplantar usuarios de tu propia sucursal")

    access_token = create_access_token_for_user(target_user)

    from app.infrastructure.core.audit import log_audit
    await log_audit(
        current_user.tenant_id or "default",
        str(current_user.id),
        current_user.username,
        "IMPERSONATE_USER",
        "USER",
        str(target_user.id),
        {"target_username": target_user.username, "target_role": target_user.role}
    )

    return {"access_token": access_token, "token_type": "bearer", "role": target_user.role}


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str = Field(
        ...,
        min_length=8,
        description="Password must be at least 8 characters long, contain at least one uppercase letter, one lowercase letter, one number, and one special character."
    )

    @field_validator("new_password")
    @classmethod
    def validate_password_strength(cls, v: str) -> str:
        if not re.search(r"[A-Z]", v):
            raise ValueError("Password must contain at least one uppercase letter")
        if not re.search(r"[a-z]", v):
            raise ValueError("Password must contain at least one lowercase letter")
        if not re.search(r"\d", v):
            raise ValueError("Password must contain at least one number")
        if not re.search(r"[@$!%*?&#]", v):
            raise ValueError("Password must contain at least one special character (@$!%*?&#)")
        return v


# El frontend usa /auth/...; las rutas sin prefijo se mantienen por compatibilidad.
@router.post("/auth/change-password")
@router.post("/change-password")
async def change_password(
    data: ChangePasswordRequest,
    current_user: User = Depends(get_current_active_user),
    service: AccountSecurityService = Depends(get_account_security_service),
):
    """
    Cambia la contraseña del usuario autenticado. Cierra todas sus sesiones y
    devuelve un token nuevo para que la sesión actual siga abierta.
    """
    user = await service.change_password(current_user, data.current_password, data.new_password)
    return {
        "message": "Contraseña actualizada exitosamente",
        "access_token": create_access_token_for_user(user),
        "token_type": "bearer",
    }


@router.post("/auth/request-activation")
@router.post("/request-activation")
@limiter.limit("5/minute")
async def request_account_activation(
    request: Request,
    data: RequestActivationInput,
):
    """
    Inicia el flujo de registro sin contraseña:
    Envía un enlace de verificación único al correo especificado.
    """
    client_ip = request.client.host if request.client else None
    return await AccountActivationService.request_activation(
        email=data.email,
        full_name=data.full_name,
        business_name=data.business_name,
        ip_address=client_ip,
    )


@router.get("/auth/verify-activation-token", response_model=VerifyTokenResponse)
@router.get("/verify-activation-token", response_model=VerifyTokenResponse)
async def verify_activation_token(token: str):
    """
    Verifica que el token sea genuino y no haya expirado para mostrar la pantalla de creación de contraseña.
    """
    return await AccountActivationService.verify_token(token)


@router.post("/auth/complete-activation", response_model=CompleteActivationResponse)
@router.post("/complete-activation", response_model=CompleteActivationResponse)
@limiter.limit("5/minute")
async def complete_account_activation(
    request: Request,
    data: CompleteActivationInput,
):
    """
    Establece la contraseña por primera vez, valida que no sea repetida y activa la cuenta.
    Retorna el access_token JWT para iniciar sesión automáticamente.
    """
    return await AccountActivationService.complete_activation(
        raw_token=data.token,
        password=data.password,
        password_confirm=data.password_confirm,
    )


class UpdateProfileRequest(BaseModel):
    full_name: str | None = None
    avatar_url: str | None = None


def _validate_avatar_url(url: str) -> str:
    """
    Solo se aceptan fotos subidas a nuestro Cloudinary: una URL arbitraria
    permitiría incrustar imágenes de terceros (rastreo de quién ve la página).
    """
    cloud = settings.CLOUDINARY_CLOUD_NAME.strip()
    allowed_prefix = f"https://res.cloudinary.com/{cloud}/" if cloud else "https://res.cloudinary.com/"
    if not url.startswith(allowed_prefix) or len(url) > 500:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La foto debe subirse desde el sistema.",
        )
    return url


@router.put("/auth/users/me/profile")
@router.put("/users/me/profile")
async def update_my_profile(
    data: UpdateProfileRequest,
    current_user: User = Depends(get_current_active_user)
):
    """
    Permite al usuario autenticado actualizar su nombre completo y foto de perfil.
    """
    if data.full_name is not None:
        current_user.full_name = data.full_name.strip()[:120] or None
    if data.avatar_url is not None:
        clean_url = data.avatar_url.strip()
        # Reenviar la foto que ya tenía (aunque sea anterior a esta regla) no es un cambio.
        if clean_url and clean_url != current_user.avatar_url:
            clean_url = _validate_avatar_url(clean_url)
        current_user.avatar_url = clean_url or None

    await current_user.save()
    return {
        "message": "Perfil actualizado exitosamente",
        "user": {
            "id": str(current_user.id),
            "username": current_user.username,
            "full_name": current_user.full_name,
            "email": current_user.email,
            "role": current_user.role,
            "avatar_url": current_user.avatar_url,
            "sucursal_id": current_user.sucursal_id,
            "tenant_id": current_user.tenant_id
        }
    }


class LoginBrandingResponse(BaseModel):
    custom_branding: bool = False
    tenant_name: str = "PEGASUS NEXUS"
    tenant_slug: str | None = None
    logo_url: str | None = None
    login_bg_image: str | None = None
    primary_color: str = "#6366f1"
    secondary_color: str = "#06b6d4"
    headline: str = "Potencia tus operaciones retail con velocidad y precisión."
    description: str = "Control total en tiempo real: Punto de venta ágil, trazabilidad exacta de inventarios, reportes inteligentes y cotizaciones B2B unificadas."
    badge_text: str = "Plataforma Segura Multi-Sucursal"


@router.get("/auth/login-branding", response_model=LoginBrandingResponse)
async def get_login_branding(slug: str | None = None, tenant: str | None = None):
    """
    Endpoint público que retorna el branding personalizado de login para un tenant
    según su slug o nombre en URL/subdominio. Si no existe, retorna el branding default.
    """
    target = slug or tenant
    if not target or not target.strip():
        return LoginBrandingResponse()

    target_str = target.strip()
    clean_target = target_str.lower()

    import unicodedata

    from app.domain.models.tenant import Tenant

    # 1. Búsqueda por slug exacto
    tenant_doc = await Tenant.find_one({"slug": clean_target})

    # 2. Búsqueda por nombre insensible a mayúsculas/minúsculas
    if not tenant_doc:
        tenant_doc = await Tenant.find_one({"name": re.compile(f"^{re.escape(target_str)}$", re.IGNORECASE)})

    # 3. Fallback: Búsqueda flexible por nombre slugificado
    if not tenant_doc:
        all_tenants = await Tenant.find().to_list()
        for t in all_tenants:
            norm_name = unicodedata.normalize('NFKD', t.name).encode('ASCII', 'ignore').decode('utf-8').lower()
            slugified = re.sub(r'[^a-z0-9]+', '-', norm_name).strip('-')
            if slugified == clean_target or clean_target in slugified:
                tenant_doc = t
                break

    if not tenant_doc:
        return LoginBrandingResponse()

    effective_slug = tenant_doc.slug
    if not effective_slug and tenant_doc.name:
        norm_name = unicodedata.normalize('NFKD', tenant_doc.name).encode('ASCII', 'ignore').decode('utf-8').lower()
        effective_slug = re.sub(r'[^a-z0-9]+', '-', norm_name).strip('-')

    s = tenant_doc.settings
    return LoginBrandingResponse(
        custom_branding=True,
        tenant_name=tenant_doc.name,
        tenant_slug=effective_slug,
        logo_url=s.logo_base64,
        login_bg_image=s.login_bg_image,
        primary_color=s.login_primary_color or s.brand_color or "#6366f1",
        secondary_color=s.login_secondary_color or "#06b6d4",
        headline=s.login_headline or f"Potencia las operaciones de {tenant_doc.name}",
        description=s.login_description or "Control total en tiempo real: Punto de venta ágil, trazabilidad exacta de inventarios y reportes.",
        badge_text=s.login_badge_text or "Portal Corporativo Multi-Sucursal"
    )
