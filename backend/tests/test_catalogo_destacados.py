"""Productos destacados: salen primero en el catálogo, con un máximo de 3."""
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import HTTPException

import tests.conftest as tc
from app.application.services.catalogo_service import (
    MAX_FEATURED_PRODUCTS,
    CatalogoService,
)
from app.domain.models.catalogo import CatalogoProducto
from app.domain.schemas.catalogo import CatalogoProductoCreate, CatalogoProductoUpdate
from app.infrastructure.repositories.catalogo_repository import (
    MongoCatalogoAuthRepository,
    MongoCatalogoConfigRepository,
    MongoCatalogoProductoRepository,
)


def _service(destacados: int, actual_destacado: bool = False) -> CatalogoService:
    producto_repo, auth_repo = AsyncMock(), AsyncMock()
    auth_repo.get_tenant.return_value = {"id": "t1", "plan": "PRO", "is_active": True}
    producto_repo.count_featured.return_value = destacados
    producto_repo.get_by_id.return_value = {"id": "p1", "is_featured": actual_destacado}
    producto_repo.update.return_value = None
    return CatalogoService(AsyncMock(), producto_repo, auth_repo)


async def test_no_se_puede_crear_un_cuarto_destacado():
    assert MAX_FEATURED_PRODUCTS == 3
    service = _service(destacados=3)
    with pytest.raises(HTTPException) as exc:
        await service.create_product("t1", CatalogoProductoCreate(title="Torta", is_featured=True))
    assert exc.value.status_code == 409
    assert "3 productos destacados" in exc.value.detail
    service.producto_repo.create.assert_not_awaited()


async def test_no_se_puede_destacar_un_cuarto_al_editar():
    service = _service(destacados=3)
    with pytest.raises(HTTPException) as exc:
        await service.update_product("t1", "p1", CatalogoProductoUpdate(is_featured=True))
    assert exc.value.status_code == 409
    service.producto_repo.update.assert_not_awaited()


@pytest.fixture
async def comercio():
    if not tc.MONGODB_AVAILABLE:
        pytest.skip("MongoDB no disponible en este entorno")
    service = CatalogoService(
        MongoCatalogoConfigRepository(),
        MongoCatalogoProductoRepository(),
        MongoCatalogoAuthRepository(),
    )
    slug = f"dest-{uuid4().hex[:10]}"
    tenant = await service.auth_repo.create_tenant("Comercio", slug)
    await service.config_repo.create(
        {"tenant_id": tenant["id"], "business_name": "Comercio", "slug": slug}
    )
    return service, tenant["id"], slug


async def _crear(service, tenant_id, *titulos):
    return {
        t: await service.create_product(tenant_id, CatalogoProductoCreate(title=t)) for t in titulos
    }


async def _destacar(service, tenant_id, producto, valor=True):
    return await service.update_product(
        tenant_id, producto.id, CatalogoProductoUpdate(is_featured=valor)
    )


async def test_mongo_destacados_salen_primero(comercio):
    service, tenant_id, slug = comercio
    p = await _crear(service, tenant_id, "P1", "P2", "P3", "P4")
    await _destacar(service, tenant_id, p["P1"])
    await _destacar(service, tenant_id, p["P3"])

    # Dentro de cada grupo se conserva el orden de siempre: el más nuevo primero
    esperado = ["P3", "P1", "P4", "P2"]
    assert [x.title for x in (await service.get_public_catalog(slug)).products] == esperado
    assert [x.title for x in await service.list_products(tenant_id)] == esperado


async def test_mongo_quitar_o_eliminar_uno_libera_el_lugar(comercio):
    service, tenant_id, _ = comercio
    p = await _crear(service, tenant_id, "P1", "P2", "P3", "P4", "P5")
    for titulo in ("P1", "P2", "P3"):
        await _destacar(service, tenant_id, p[titulo])
    with pytest.raises(HTTPException):
        await _destacar(service, tenant_id, p["P4"])

    # Guardar cambios en uno ya destacado no cuenta como otro
    editado = await service.update_product(
        tenant_id, p["P1"].id, CatalogoProductoUpdate(price=20, is_featured=True)
    )
    assert editado.price == 20

    await _destacar(service, tenant_id, p["P1"], False)
    assert (await _destacar(service, tenant_id, p["P4"])).is_featured
    await service.delete_product(tenant_id, p["P2"].id)
    assert (await _destacar(service, tenant_id, p["P5"])).is_featured


async def test_mongo_catalogo_con_destacados_de_mas_solo_fija_tres(comercio):
    service, tenant_id, slug = comercio
    await _crear(service, tenant_id, "P1", "P2", "P3", "P4", "P5")
    # Datos anteriores al límite
    await CatalogoProducto.find({"tenant_id": tenant_id}).update({"$set": {"is_featured": True}})

    productos = (await service.get_public_catalog(slug)).products
    assert [x.title for x in productos] == ["P5", "P4", "P3", "P2", "P1"]
    assert [x.is_featured for x in productos] == [True, True, True, False, False]


async def test_mongo_el_limite_es_por_comercio(comercio):
    service, tenant_id, _ = comercio
    p = await _crear(service, tenant_id, "P1", "P2", "P3")
    for producto in p.values():
        await _destacar(service, tenant_id, producto)
    otro = await service.auth_repo.create_tenant("Otro", f"otro-{uuid4().hex[:8]}")
    nuevo = await service.create_product(
        otro["id"], CatalogoProductoCreate(title="Suyo", is_featured=True)
    )
    assert nuevo.is_featured
