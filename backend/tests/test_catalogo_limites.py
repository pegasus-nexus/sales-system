"""Plan gratuito del catálogo: límites, empresas archivadas, conteo y descripciones."""
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

import tests.conftest as tc
from app.api.v1.endpoints import (
    catalogo as catalogo_endpoints,
    upload as upload_endpoints,
)
from app.application.services.catalogo_service import (
    FREE_MAX_IMAGE_MB,
    FREE_MAX_PRODUCTS,
    CatalogoService,
)
from app.domain.models.user import UserRole
from app.domain.schemas.catalogo import (
    CatalogoConfigUpdate,
    CatalogoProductoCreate,
    CatalogoProductoUpdate,
)
from app.infrastructure.auth import get_current_active_user
from app.infrastructure.repositories.catalogo_repository import (
    MongoCatalogoAuthRepository,
    MongoCatalogoConfigRepository,
    MongoCatalogoProductoRepository,
)

NOW = datetime.now(UTC)
MAX_BYTES = FREE_MAX_IMAGE_MB * 1024 * 1024
CONFIG = {
    "id": "cfg-1", "tenant_id": "t1", "business_name": "Mi Tienda", "slug": "mi-tienda",
    "primary_color": "#000000", "secondary_color": "#ffffff", "logo_url": None,
    "whatsapp_number": "+59170011223", "currency_symbol": "Bs.", "is_active": True,
    "created_at": NOW, "updated_at": NOW,
}
PRODUCTO = {
    "id": "p1", "tenant_id": "t1", "title": "Torta", "price": 10.0, "currency_symbol": "Bs.",
    "images": [], "category": "General", "is_available": True, "is_featured": False,
    "order": 0, "created_at": NOW, "updated_at": NOW,
}


def _service(plan="FREE", tenant_activo=True, productos=0) -> CatalogoService:
    config_repo, producto_repo, auth_repo = AsyncMock(), AsyncMock(), AsyncMock()
    auth_repo.get_tenant.return_value = {"id": "t1", "plan": plan, "is_active": tenant_activo}
    config_repo.get_by_slug.return_value = CONFIG
    producto_repo.list_by_tenant.return_value = []
    producto_repo.count_by_tenant.return_value = productos
    producto_repo.create.return_value = PRODUCTO
    return CatalogoService(config_repo, producto_repo, auth_repo)


def test_topes_acordados():
    assert (FREE_MAX_PRODUCTS, FREE_MAX_IMAGE_MB) == (50, 5)


async def test_free_puede_crear_el_producto_50():
    service = _service(productos=49)
    await service.create_product("t1", CatalogoProductoCreate(title="Torta"))
    service.producto_repo.create.assert_awaited_once()


async def test_free_no_puede_crear_el_producto_51():
    service = _service(productos=50)
    with pytest.raises(HTTPException) as exc:
        await service.create_product("t1", CatalogoProductoCreate(title="Torta"))
    assert exc.value.status_code == 403
    assert "50 productos" in exc.value.detail
    service.producto_repo.create.assert_not_awaited()


async def test_plan_de_pago_no_tiene_tope_de_productos():
    service = _service(plan="PRO", productos=500)
    await service.create_product("t1", CatalogoProductoCreate(title="Torta"))
    service.producto_repo.create.assert_awaited_once()


async def test_catalogo_de_empresa_archivada_no_es_publico():
    service = _service(tenant_activo=False)
    with pytest.raises(HTTPException) as exc:
        await service.get_public_catalog("mi-tienda")
    assert exc.value.status_code == 404
    service.producto_repo.list_by_tenant.assert_not_awaited()


# ── HTTP: subida de imágenes y listado global ─────────────────────────

def _client(service: CatalogoService, role=UserRole.CATALOGO_MERCHANT) -> TestClient:
    app = FastAPI()
    app.include_router(upload_endpoints.router)
    app.include_router(catalogo_endpoints.router)
    app.dependency_overrides[get_current_active_user] = lambda: SimpleNamespace(
        tenant_id="t1", role=role
    )
    app.dependency_overrides[catalogo_endpoints.get_catalogo_service] = lambda: service
    return TestClient(app)


@pytest.mark.parametrize(
    ("plan", "size", "esperado"),
    [("FREE", MAX_BYTES, 200), ("FREE", MAX_BYTES + 1, 413), ("PRO", MAX_BYTES + 1, 200)],
)
def test_tope_de_imagen_segun_plan(plan, size, esperado):
    with (
        patch.object(upload_endpoints.settings, "CLOUDINARY_CLOUD_NAME", "demo"),
        patch.object(
            upload_endpoints.cloudinary.uploader, "upload",
            return_value={"secure_url": "https://img/x.jpg"},
        ) as subir,
    ):
        res = _client(_service(plan=plan)).post(
            "/upload", files={"file": ("foto.jpg", b"0" * size, "image/jpeg")}
        )
    assert res.status_code == esperado
    assert subir.called is (esperado == 200)
    if esperado == 413:
        assert "5 MB" in res.json()["detail"]


def test_listado_global_usa_el_conteo_del_repositorio():
    service = _service(productos=3)
    service.config_repo.list_active.return_value = [CONFIG]
    res = _client(service, role=UserRole.SUPERADMIN).get("/catalogo/admin/all-catalogs")
    assert res.status_code == 200
    assert res.json()[0]["products_count"] == 3
    assert res.json()[0]["created_at"] == NOW.isoformat()


def test_listado_global_solo_para_superadmin():
    res = _client(_service()).get("/catalogo/admin/all-catalogs")
    assert res.status_code == 403


# ── Integración con MongoDB ───────────────────────────────────────────

@pytest.fixture
async def comercio():
    if not tc.MONGODB_AVAILABLE:
        pytest.skip("MongoDB no disponible en este entorno")
    service = CatalogoService(
        MongoCatalogoConfigRepository(),
        MongoCatalogoProductoRepository(),
        MongoCatalogoAuthRepository(),
    )
    slug = f"test-{uuid4().hex[:10]}"
    tenant = await service.auth_repo.create_tenant("Comercio Test", slug)
    await service.config_repo.create(
        {"tenant_id": tenant["id"], "business_name": "Comercio Test", "slug": slug}
    )
    return service, tenant["id"], slug


async def test_mongo_descripciones_se_pueden_borrar(comercio):
    service, tenant_id, _ = comercio
    await service.update_tenant_config(tenant_id, CatalogoConfigUpdate(description="Eslogan"))
    config = await service.update_tenant_config(tenant_id, CatalogoConfigUpdate(description=""))
    assert not config.description
    assert not (await service.get_tenant_config(tenant_id)).description

    prod = await service.create_product(
        tenant_id, CatalogoProductoCreate(title="Torta", description="Con cerezas")
    )
    await service.update_product(tenant_id, prod.id, CatalogoProductoUpdate(description=""))
    assert not (await service.list_products(tenant_id))[0].description


async def test_mongo_conteo_excluye_eliminados_e_incluye_pausados(comercio):
    service, tenant_id, _ = comercio
    borrado = await service.create_product(tenant_id, CatalogoProductoCreate(title="Uno"))
    await service.create_product(tenant_id, CatalogoProductoCreate(title="Dos", is_available=False))
    await service.create_product(tenant_id, CatalogoProductoCreate(title="Tres"))
    await service.delete_product(tenant_id, borrado.id)

    resumen = {c["tenant_id"]: c for c in await service.list_all_catalogs()}
    assert resumen[tenant_id]["products_count"] == 2


async def test_mongo_eliminar_libera_cupo_del_plan_gratuito(comercio):
    service, tenant_id, _ = comercio
    with patch("app.application.services.catalogo_service.FREE_MAX_PRODUCTS", 1):
        prod = await service.create_product(tenant_id, CatalogoProductoCreate(title="Uno"))
        with pytest.raises(HTTPException) as exc:
            await service.create_product(tenant_id, CatalogoProductoCreate(title="Dos"))
        assert exc.value.status_code == 403
        await service.delete_product(tenant_id, prod.id)
        await service.create_product(tenant_id, CatalogoProductoCreate(title="Dos"))


async def test_mongo_archivar_oculta_y_restaurar_devuelve_el_catalogo(comercio):
    from app.domain.models.tenant import Tenant

    service, tenant_id, slug = comercio
    assert (await service.get_public_catalog(slug)).config.slug == slug

    tenant = await Tenant.get(tenant_id)
    await tenant.soft_delete()
    with pytest.raises(HTTPException) as exc:
        await service.get_public_catalog(slug)
    assert exc.value.status_code == 404

    tenant.is_active = True
    await tenant.save()
    assert (await service.get_public_catalog(slug)).config.slug == slug
