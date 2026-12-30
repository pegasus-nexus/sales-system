"""Cambio del enlace público del catálogo: sugerencias, reserva del anterior y límite de 30 días."""
import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

import tests.conftest as tc
from app.api.v1.endpoints import catalogo as catalogo_endpoints
from app.application.services.catalogo_service import (
    FREE_SLUG_CHANGE_DAYS,
    CatalogoService,
)
from app.domain.models.user import UserRole
from app.domain.schemas.catalogo import CatalogoConfigUpdate
from app.infrastructure.auth import get_current_active_user
from app.infrastructure.repositories.catalogo_repository import (
    MongoCatalogoAuthRepository,
    MongoCatalogoConfigRepository,
    MongoCatalogoProductoRepository,
)

NOW = datetime.now(UTC)


def _config(**extra):
    return {
        "id": "cfg-1", "tenant_id": "t1", "business_name": "GUM gimnasio", "slug": "next-leveles",
        "primary_color": "#000000", "secondary_color": "#ffffff", "whatsapp_number": "",
        "currency_symbol": "Bs.", "is_active": True, "created_at": NOW, "updated_at": NOW,
        "previous_slugs": [], "slug_changed_at": None, **extra,
    }


def _service(config=None, plan="FREE", ocupados=()) -> CatalogoService:
    config = config or _config()
    config_repo, auth_repo = AsyncMock(), AsyncMock()
    auth_repo.get_tenant.return_value = {"id": "t1", "plan": plan, "is_active": True}
    config_repo.get_by_tenant_id.return_value = config
    config_repo.is_slug_available.side_effect = lambda slug, exclude_tenant_id=None: slug not in ocupados
    config_repo.change_slug.side_effect = lambda tenant_id, current, new: {
        **config, "slug": new, "slug_changed_at": datetime.now(UTC),
    }
    return CatalogoService(config_repo, AsyncMock(), auth_repo)


async def test_texto_se_convierte_en_enlace_disponible():
    check = await _service().check_slug("t1", "GUM Gimnasio ñandú!")
    assert (check.slug, check.available, check.suggestion) == ("gum-gimnasio-nandu", True, None)


async def test_ocupado_propone_el_siguiente_libre():
    service = _service(ocupados={"gum-gimnasio", "gum-gimnasio-2"})
    check = await service.check_slug("t1", "GUM gimnasio")
    assert (check.available, check.suggestion) == (False, "gum-gimnasio-3")


async def test_enlace_largo_o_corto_respeta_los_limites():
    service = _service(ocupados={"a" * 60})
    largo = await service.check_slug("t1", "a" * 100)
    assert len(largo.slug) == 60
    assert len(largo.suggestion) <= 60
    assert (await service.check_slug("t1", "x")).slug == "cat-x"


async def test_primer_cambio_se_permite_y_bloquea_30_dias():
    service = _service()
    config = await service.change_slug("t1", "GUM gimnasio")
    assert config.slug == "gum-gimnasio"
    service.config_repo.change_slug.assert_awaited_once_with("t1", "next-leveles", "gum-gimnasio")
    restante = config.slug_change_available_at - datetime.now(UTC)
    assert timedelta(days=29, hours=23) < restante <= timedelta(days=FREE_SLUG_CHANGE_DAYS)


@pytest.mark.parametrize(
    ("dias", "plan", "permitido"),
    [(29, "FREE", False), (31, "FREE", True), (1, "PRO", True)],
)
async def test_limite_de_30_dias_solo_en_plan_gratuito(dias, plan, permitido):
    # Mongo devuelve fechas sin zona horaria
    changed_at = (datetime.now(UTC) - timedelta(days=dias)).replace(tzinfo=None)
    service = _service(_config(slug_changed_at=changed_at), plan=plan)
    if permitido:
        assert (await service.change_slug("t1", "otro-enlace")).slug == "otro-enlace"
        return
    with pytest.raises(HTTPException) as exc:
        await service.change_slug("t1", "otro-enlace")
    assert exc.value.status_code == 403
    assert "en 1 día." in exc.value.detail
    service.config_repo.change_slug.assert_not_awaited()


async def test_repetir_el_mismo_enlace_no_gasta_el_cambio():
    service = _service()
    assert (await service.change_slug("t1", "Next Leveles")).slug == "next-leveles"
    service.config_repo.change_slug.assert_not_awaited()


async def test_enlace_ocupado_devuelve_409_con_alternativa():
    service = _service(ocupados={"gum-gimnasio"})
    with pytest.raises(HTTPException) as exc:
        await service.change_slug("t1", "GUM gimnasio")
    assert exc.value.status_code == 409
    assert "gum-gimnasio-2" in exc.value.detail
    service.config_repo.change_slug.assert_not_awaited()


def test_endpoints_usan_el_tenant_de_la_sesion():
    service = _service()
    app = FastAPI()
    app.include_router(catalogo_endpoints.router)
    app.dependency_overrides[catalogo_endpoints.get_catalogo_service] = lambda: service
    assert TestClient(app).put("/catalogo/slug", json={"slug": "x"}).status_code == 401

    app.dependency_overrides[get_current_active_user] = lambda: SimpleNamespace(
        tenant_id="t1", role=UserRole.CATALOGO_MERCHANT
    )
    client = TestClient(app)
    check = client.get("/catalogo/slug/check", params={"text": "GUM gimnasio"})
    assert check.json() == {"slug": "gum-gimnasio", "available": True, "suggestion": None}
    res = client.put("/catalogo/slug", json={"slug": "gum-gimnasio", "tenant_id": "ajeno"})
    assert res.status_code == 200
    assert res.json()["slug"] == "gum-gimnasio"
    assert res.json()["slug_change_available_at"]
    assert "previous_slugs" not in res.json()
    service.config_repo.change_slug.assert_awaited_once_with("t1", "next-leveles", "gum-gimnasio")


# ── Integración con MongoDB ───────────────────────────────────────────

@pytest.fixture
async def comercios():
    """Dos comercios gratuitos independientes, con enlaces únicos por ejecución."""
    if not tc.MONGODB_AVAILABLE:
        pytest.skip("MongoDB no disponible en este entorno")
    service = CatalogoService(
        MongoCatalogoConfigRepository(),
        MongoCatalogoProductoRepository(),
        MongoCatalogoAuthRepository(),
    )
    uid = uuid4().hex[:8]
    ids = []
    for nombre in ("uno", "dos"):
        tenant = await service.auth_repo.create_tenant(nombre, f"{nombre}-{uid}")
        await service.config_repo.create(
            {"tenant_id": tenant["id"], "business_name": nombre, "slug": f"{nombre}-{uid}"}
        )
        ids.append(tenant["id"])
    return service, ids[0], ids[1], uid


async def _vencer_limite(tenant_id: str) -> None:
    from app.domain.models.catalogo import CatalogoConfig

    config = await CatalogoConfig.find_one({"tenant_id": tenant_id})
    config.slug_changed_at = datetime.now(UTC) - timedelta(days=31)
    await config.save()


async def test_mongo_enlaces_anteriores_siguen_funcionando(comercios):
    service, uno, _, uid = comercios
    await service.change_slug(uno, f"nuevo-{uid}")
    await _vencer_limite(uno)
    await service.change_slug(uno, f"final-{uid}")

    for slug in (f"uno-{uid}", f"nuevo-{uid}", f"final-{uid}"):
        publico = await service.get_public_catalog(slug)
        assert publico.config.tenant_id == uno
        assert publico.config.slug == f"final-{uid}"
        assert publico.config.slug_change_available_at is None


async def test_mongo_nadie_puede_tomar_un_enlace_anterior(comercios):
    service, uno, dos, uid = comercios
    await service.change_slug(uno, f"nuevo-{uid}")
    with pytest.raises(HTTPException) as exc:
        await service.change_slug(dos, f"uno-{uid}")
    assert exc.value.status_code == 409
    # Tampoco un comercio que se registra después
    assert await service._generate_unique_slug(f"uno-{uid}") != f"uno-{uid}"


async def test_mongo_puede_volver_a_su_enlace_anterior(comercios):
    from app.domain.models.catalogo import CatalogoConfig

    service, uno, _, uid = comercios
    await service.change_slug(uno, f"nuevo-{uid}")
    await _vencer_limite(uno)
    assert (await service.change_slug(uno, f"uno-{uid}")).slug == f"uno-{uid}"
    config = await CatalogoConfig.find_one({"tenant_id": uno})
    assert config.previous_slugs == [f"nuevo-{uid}"]


async def test_mongo_limite_se_mantiene_al_guardar_la_personalizacion(comercios):
    service, uno, _, uid = comercios
    await service.change_slug(uno, f"nuevo-{uid}")
    config = await service.update_tenant_config(
        uno, CatalogoConfigUpdate(business_name="Otro nombre", slug=f"colado-{uid}")
    )
    assert config.slug == f"nuevo-{uid}"
    assert config.slug_change_available_at is not None
    with pytest.raises(HTTPException) as exc:
        await service.change_slug(uno, f"otro-{uid}")
    assert exc.value.status_code == 403


async def test_mongo_dos_comercios_piden_el_mismo_enlace_a_la_vez(comercios):
    service, uno, dos, uid = comercios
    resultados = await asyncio.gather(
        service.change_slug(uno, f"disputado-{uid}"),
        service.change_slug(dos, f"disputado-{uid}"),
        return_exceptions=True,
    )
    errores = [r for r in resultados if isinstance(r, Exception)]
    assert len(errores) == 1
    assert isinstance(errores[0], HTTPException)
    assert errores[0].status_code == 409


async def test_mongo_doble_clic_solo_aplica_un_cambio(comercios):
    service, uno, _, uid = comercios
    repo = service.config_repo
    a, b = await asyncio.gather(
        repo.change_slug(uno, f"uno-{uid}", f"a-{uid}"),
        repo.change_slug(uno, f"uno-{uid}", f"b-{uid}"),
    )
    assert [a, b].count(None) == 1
