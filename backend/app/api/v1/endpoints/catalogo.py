import html
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import HTMLResponse

from app.application.services.catalogo_service import CatalogoService
from app.domain.models.user import User, UserRole
from app.domain.schemas.catalogo import (
    CatalogoAuthResponse,
    CatalogoConfigOut,
    CatalogoConfigUpdate,
    CatalogoGoogleAuthRequest,
    CatalogoProductoCreate,
    CatalogoProductoOut,
    CatalogoProductoUpdate,
    CatalogoRegisterRequest,
    CatalogoSlugCheckOut,
    CatalogoSlugUpdate,
    PublicCatalogoResponse,
)
from app.infrastructure.auth import get_current_active_user, require_roles
from app.infrastructure.repositories.catalogo_repository import (
    MongoCatalogoAuthRepository,
    MongoCatalogoConfigRepository,
    MongoCatalogoProductoRepository,
)

router = APIRouter(prefix="/catalogo", tags=["catalogo"])

# Mismos roles que admite /catalogo/admin en el frontend (SUPERADMIN siempre pasa)
require_catalog_manager = require_roles([UserRole.CATALOGO_MERCHANT, UserRole.ADMIN_MATRIZ])


def get_catalogo_service() -> CatalogoService:
    config_repo = MongoCatalogoConfigRepository()
    producto_repo = MongoCatalogoProductoRepository()
    auth_repo = MongoCatalogoAuthRepository()
    return CatalogoService(config_repo, producto_repo, auth_repo)


# ==========================================
# Endpoints Públicos (Sin Autenticación)
# ==========================================

@router.post("/register", response_model=CatalogoAuthResponse, status_code=status.HTTP_201_CREATED)
async def register_merchant(
    req: CatalogoRegisterRequest,
    service: CatalogoService = Depends(get_catalogo_service)
):
    """
    Registro rápido para nuevos comercios en el servicio de catálogos digitales.
    Crea automáticamente el tenant, usuario administrador y configuración inicial.
    """
    return await service.register_merchant(req)


@router.post("/google-auth", response_model=CatalogoAuthResponse)
async def google_auth_merchant(
    req: CatalogoGoogleAuthRequest,
    service: CatalogoService = Depends(get_catalogo_service)
):
    """
    Inicio de sesión o registro con 1 clic mediante Google OAuth (Google Identity Services).
    """
    return await service.google_auth_merchant(req)


@router.get("/public/{slug}", response_model=PublicCatalogoResponse)
async def get_public_catalog(
    slug: str,
    service: CatalogoService = Depends(get_catalogo_service)
):
    """
    Consulta pública para clientes y redes sociales.
    Retorna la configuración de marca (logo, colores, WhatsApp) y la lista de productos disponibles.
    """
    return await service.get_public_catalog(slug)


@router.get("/og/{slug}", response_class=HTMLResponse)
async def get_catalog_og_preview(
    slug: str,
    service: CatalogoService = Depends(get_catalogo_service)
):
    """
    Endpoint HTML estático con Open Graph tags para rastreadores (WhatsApp, Facebook, Twitter, Telegram).
    """
    try:
        catalog_data = await service.get_public_catalog(slug)
        cfg = catalog_data.config
        title = html.escape(cfg.business_name or "Catálogo Digital")
        desc = html.escape(cfg.description or f"Catálogo digital de {title}. Realiza tus pedidos en línea por WhatsApp.")
        logo_url = html.escape(cfg.logo_url or cfg.banner_url or "https://app.pegasus-nexus.com/vite.svg")
    except Exception:
        title = "Catálogo Digital"
        desc = "Explora nuestro catálogo de productos y haz tu pedido directamente por WhatsApp."
        logo_url = "https://app.pegasus-nexus.com/vite.svg"

    redirect_url = f"https://app.pegasus-nexus.com/c/{quote(slug, safe='')}"

    html_content = f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8">
  <title>{title} | Catálogo Digital</title>
  <meta name="description" content="{desc}">
  <meta property="og:type" content="website">
  <meta property="og:site_name" content="{title}">
  <meta property="og:title" content="{title}">
  <meta property="og:description" content="{desc}">
  <meta property="og:url" content="{redirect_url}">
  <meta property="og:image" content="{logo_url}">
  <meta property="og:image:secure_url" content="{logo_url}">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="{title}">
  <meta name="twitter:description" content="{desc}">
  <meta name="twitter:image" content="{logo_url}">
  <link rel="canonical" href="{redirect_url}">
  <meta http-equiv="refresh" content="0; url={redirect_url}">
  <script>window.location.replace("{redirect_url}");</script>
</head>
<body style="font-family:sans-serif; text-align:center; padding:2rem; background:#0a0a0a; color:#fff;">
  <h1>{title}</h1>
  <p>{desc}</p>
  <p><a href="{redirect_url}" style="color:#6366f1;">Abrir Catálogo</a></p>
</body>
</html>"""
    return HTMLResponse(content=html_content, status_code=200)


@router.get("/check-slug/{slug}")
async def check_slug_availability(
    slug: str,
    service: CatalogoService = Depends(get_catalogo_service)
):
    """
    Verifica en tiempo real si un slug está disponible para ser usado por un comercio.
    """
    available = await service.config_repo.is_slug_available(slug)
    return {"slug": slug, "available": available}


@router.get("/check-email/{email}")
async def check_email_availability(
    email: str,
    service: CatalogoService = Depends(get_catalogo_service)
):
    """
    Verifica si un correo electrónico ya está registrado en la plataforma.
    """
    existing_user = await service.auth_repo.find_user_by_email(email.strip().lower())
    return {"email": email, "exists": existing_user is not None}


# ==========================================
# Endpoints Protegidos (Gestión del Comercio)
# ==========================================

@router.get("/config", response_model=CatalogoConfigOut)
async def get_my_catalog_config(
    current_user: User = Depends(require_catalog_manager),
    service: CatalogoService = Depends(get_catalogo_service)
):
    """
    Obtiene la configuración visual y de contacto del catálogo del comercio autenticado.
    """
    return await service.get_tenant_config(current_user.tenant_id)


@router.put("/config", response_model=CatalogoConfigOut)
async def update_my_catalog_config(
    updates: CatalogoConfigUpdate,
    current_user: User = Depends(require_catalog_manager),
    service: CatalogoService = Depends(get_catalogo_service)
):
    """
    Actualiza colores, logo, teléfono de WhatsApp o slug del catálogo.
    """
    return await service.update_tenant_config(current_user.tenant_id, updates)


@router.get("/slug/check", response_model=CatalogoSlugCheckOut)
async def check_my_slug(
    text: str = Query(..., min_length=1, max_length=100),
    current_user: User = Depends(require_catalog_manager),
    service: CatalogoService = Depends(get_catalogo_service)
):
    """
    Convierte un texto en enlace, indica si está libre para este comercio y propone una alternativa.
    """
    return await service.check_slug(current_user.tenant_id, text)


@router.put("/slug", response_model=CatalogoConfigOut)
async def change_my_slug(
    data: CatalogoSlugUpdate,
    current_user: User = Depends(require_catalog_manager),
    service: CatalogoService = Depends(get_catalogo_service)
):
    """
    Cambia el enlace público del catálogo. El anterior sigue funcionando.
    """
    return await service.change_slug(current_user.tenant_id, data.slug)


@router.get("/productos", response_model=list[CatalogoProductoOut])
async def list_my_products(
    current_user: User = Depends(require_catalog_manager),
    service: CatalogoService = Depends(get_catalogo_service)
):
    """
    Lista todos los productos del catálogo del comercio autenticado.
    """
    return await service.list_products(current_user.tenant_id)


@router.post("/productos", response_model=CatalogoProductoOut, status_code=status.HTTP_201_CREATED)
async def create_product(
    data: CatalogoProductoCreate,
    current_user: User = Depends(require_catalog_manager),
    service: CatalogoService = Depends(get_catalogo_service)
):
    """
    Crea un nuevo producto en el catálogo digital.
    """
    return await service.create_product(current_user.tenant_id, data)


@router.put("/productos/{product_id}", response_model=CatalogoProductoOut)
async def update_product(
    product_id: str,
    data: CatalogoProductoUpdate,
    current_user: User = Depends(require_catalog_manager),
    service: CatalogoService = Depends(get_catalogo_service)
):
    """
    Actualiza datos, fotos, precio o visibilidad de un producto del catálogo.
    """
    return await service.update_product(current_user.tenant_id, product_id, data)


@router.delete("/productos/{product_id}")
async def delete_product(
    product_id: str,
    current_user: User = Depends(require_catalog_manager),
    service: CatalogoService = Depends(get_catalogo_service)
):
    """
    Elimina (soft-delete) un producto del catálogo digital.
    """
    return await service.delete_product(current_user.tenant_id, product_id)


# ==========================================
# Endpoints de Observabilidad SaaS (Superadmin)
# ==========================================

@router.get("/admin/all-catalogs")
async def list_all_catalogs_admin(
    current_user: User = Depends(get_current_active_user),
    service: CatalogoService = Depends(get_catalogo_service)
):
    """
    [SUPERADMIN] Lista todos los catálogos digitales creados por clientes, con enlace público y conteo de productos.
    """
    if current_user.role not in [UserRole.SUPERADMIN, UserRole.SUPERADMIN_STAFF]:
        raise HTTPException(status_code=403, detail="No autorizado para ver catálogos globales")

    return await service.list_all_catalogs()
