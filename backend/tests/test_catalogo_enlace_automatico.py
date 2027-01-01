"""Enlace automático: cada comercio recibe uno distinto y nunca se duplica su catálogo."""
import asyncio
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from bson import ObjectId
from fastapi import HTTPException

import tests.conftest as tc
from app.application.services.catalogo_service import CatalogoService
from app.domain.models.catalogo import CatalogoConfig
from app.domain.schemas.catalogo import CatalogoRegisterRequest
from app.infrastructure.repositories.catalogo_repository import (
    MongoCatalogoAuthRepository,
    MongoCatalogoConfigRepository,
    MongoCatalogoProductoRepository,
)


async def test_si_todos_los_enlaces_estan_ocupados_avisa():
    config_repo = AsyncMock()
    config_repo.create.return_value = None
    config_repo.get_by_tenant_id.return_value = None
    service = CatalogoService(config_repo, AsyncMock(), AsyncMock())
    with pytest.raises(HTTPException) as exc:
        await service.get_tenant_config("t1")
    assert exc.value.status_code == 409


@pytest.fixture
async def service():
    if not tc.MONGODB_AVAILABLE:
        pytest.skip("MongoDB no disponible en este entorno")
    # Los tests inician Beanie sin índices; en la app lo crea init_db
    await CatalogoConfig.get_motor_collection().create_index([("slug", 1)], unique=True)
    return CatalogoService(
        MongoCatalogoConfigRepository(),
        MongoCatalogoProductoRepository(),
        MongoCatalogoAuthRepository(),
    )


async def test_mongo_comercios_creados_a_la_vez_reciben_enlaces_distintos(service):
    # Los ids creados en el mismo momento comparten los primeros caracteres
    primero, segundo = str(ObjectId()), str(ObjectId())
    assert primero[:6] == segundo[:6]
    a = await service.get_tenant_config(primero)
    b = await service.get_tenant_config(segundo)
    assert a.slug != b.slug


async def test_mongo_peticiones_simultaneas_no_duplican_el_catalogo(service):
    tenant_id = str(ObjectId())
    configs = await asyncio.gather(*(service.get_tenant_config(tenant_id) for _ in range(5)))
    assert len({c.id for c in configs}) == 1
    assert await CatalogoConfig.find({"tenant_id": tenant_id}).count() == 1


async def test_mongo_registro_con_enlace_recien_ocupado_recibe_otro(service, monkeypatch):
    nombre = f"Tienda {uuid4().hex[:8]}"
    ocupado = nombre.lower().replace(" ", "-")
    await service.config_repo.create(
        {"tenant_id": str(ObjectId()), "business_name": "Otro", "slug": ocupado}
    )
    # Simula que el enlace se ocupó justo después de comprobar que estaba libre
    monkeypatch.setattr(service, "_generate_unique_slug", AsyncMock(return_value=ocupado))

    respuesta = await service.register_merchant(
        CatalogoRegisterRequest(
            first_name="Ana",
            last_name="Demo",
            company_name=nombre,
            email=f"{uuid4().hex[:8]}@example.com",
            password="clave-demo",
        )
    )
    assert respuesta.slug.startswith(f"{ocupado}-")
    assert (await service.get_public_catalog(respuesta.slug)).config.business_name == nombre
