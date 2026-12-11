"""Estudio de Marketing: lógica del servicio con IA y repositorio simulados, y acceso solo SaaS.

No requiere MongoDB ni GEMINI_API_KEY.
"""
from types import SimpleNamespace

import pytest
from beanie import init_beanie
from fastapi import HTTPException
from fastapi.routing import APIRoute
from motor.motor_asyncio import AsyncIOMotorClient

from app.api.v1.endpoints import marketing as marketing_endpoints
from app.application.services.marketing_service import (
    MarketingNotFoundError,
    MarketingService,
)
from app.domain.models.marketing import PLATFORM_SCOPE, MarketingBrand, MarketingVideo
from app.domain.models.user import UserRole
from app.domain.repositories.marketing_repository import (
    MarketingContentGenerator,
    MarketingGenerationError,
    MarketingRepository,
)
from app.domain.schemas.marketing import MarcaUpdate
from app.infrastructure.ai.gemini_marketing_generator import parse_json_response


class _OfflineDB:
    """Base Motor perezosa que responde buildInfo sin red (init_beanie lo consulta)."""

    def __init__(self, db):
        self._db = db

    async def command(self, cmd, *args, **kwargs):
        return {"version": "7.0.0"}

    def __getitem__(self, item):
        return self._db[item]

    def __getattr__(self, name):
        return getattr(self._db, name)


@pytest.fixture(autouse=True)
async def beanie_sin_red():
    """Inicializa los modelos sin MongoDB: cliente perezoso y sin crear índices."""
    client = AsyncIOMotorClient("mongodb://127.0.0.1:1", serverSelectionTimeoutMS=1)
    await init_beanie(
        database=_OfflineDB(client["marketing_unit"]),
        document_models=[MarketingBrand, MarketingVideo],
        skip_indexes=True,
    )
    yield
    client.close()


GUION_OK = {
    "titulo": "La caja que no cuadra",
    "pilar": "Dolor del comerciante",
    "tema": "Cierre de caja",
    "duracion_segundos": 40,
    "ganchos": ["¿Tu caja nunca cuadra?", "Otro", "Otro más"],
    "gancho_elegido": 7,
    "escenas": [{"n": 1, "tiempo": "0-3 s", "visual": "Cajera preocupada", "tipo": "IA"}],
    "locucion_completa": "…",
    "publicacion": {"descripcion": "desc", "hashtags": ["#pymes"]},
    "verificar": [],
}
FLOW_OK = {
    "bloque_estilo": "Warm cinematic, vertical 9:16",
    "clips": [{"n": 1, "escena": 1, "prompt": "A cashier…"}],
}


class FakeRepo(MarketingRepository):
    def __init__(self):
        self.brand = None
        self.videos = {}
        self.counter = 0

    async def get_brand(self, scope):
        assert scope == PLATFORM_SCOPE
        return self.brand

    async def save_brand(self, brand):
        self.brand = brand
        return brand

    async def list_videos(self, scope, limit=50):
        assert scope == PLATFORM_SCOPE
        return sorted(self.videos.values(), key=lambda v: v.created_at, reverse=True)[:limit]

    async def get_video(self, video_id, scope):
        assert scope == PLATFORM_SCOPE
        return self.videos.get(video_id)

    async def save_video(self, video):
        if video.id is None:
            self.counter += 1
            video.id = f"{self.counter:024x}"
        self.videos[str(video.id)] = video
        return video

    async def delete_video(self, video_id, scope):
        return self.videos.pop(video_id, None) is not None


class FakeGenerator(MarketingContentGenerator):
    def __init__(self, *responses):
        self.responses = list(responses)
        self.prompts = []

    async def generate_json(self, prompt):
        self.prompts.append(prompt)
        return self.responses.pop(0)


async def test_generate_script_and_flow_package():
    repo = FakeRepo()
    gen = FakeGenerator(GUION_OK, FLOW_OK)
    svc = MarketingService(repo, gen)

    video = await svc.generate_script(tema="Cierre de caja", pilar=None, user_email="admin@x.com")
    assert video.tenant_id == PLATFORM_SCOPE
    assert video.estado == "GUION_LISTO"
    assert video.guion["gancho_elegido"] == 2  # índice fuera de rango se acota
    assert "Cierre de caja" in gen.prompts[0]
    assert "Funciones reales" in gen.prompts[0]  # el brief de marca va en el prompt

    video = await svc.generate_flow_package(str(video.id))
    assert video.estado == "FLOW_LISTO"
    assert video.paquete_flow["clips"][0]["prompt"].startswith("A cashier")


async def test_invalid_ai_output_raises_generation_error():
    svc = MarketingService(FakeRepo(), FakeGenerator({"titulo": "sin escenas"}))
    with pytest.raises(MarketingGenerationError):
        await svc.generate_script(tema=None, pilar=None, user_email=None)


async def test_pilar_rotation_and_brand_update():
    repo = FakeRepo()
    svc = MarketingService(repo, FakeGenerator(dict(GUION_OK, pilar="A")))
    await svc.update_brand(MarcaUpdate(nombre="Pegasus Nexus", pilares=["A", "B", " "]), "admin@x.com")
    assert repo.brand.pilares == ["A", "B"]
    assert repo.brand.tenant_id == PLATFORM_SCOPE

    await svc.generate_script(tema=None, pilar=None, user_email=None)
    recientes = await repo.list_videos(PLATFORM_SCOPE)
    assert svc.pick_pilar(["A", "B"], recientes) == "B"


async def test_missing_video_raises_not_found():
    svc = MarketingService(FakeRepo(), FakeGenerator())
    with pytest.raises(MarketingNotFoundError):
        await svc.generate_flow_package("noexiste")


def test_parse_json_response_tolerates_fences():
    assert parse_json_response('```json\n{"a": 1}\n```') == {"a": 1}
    with pytest.raises(MarketingGenerationError):
        parse_json_response("no es json")


async def test_every_marketing_route_is_saas_admin_only():
    routes = [r for r in marketing_endpoints.router.routes if isinstance(r, APIRoute)]
    assert len(routes) == 8
    checker = marketing_endpoints.SaasAdmin.dependency
    for route in routes:
        calls = [d.call for d in route.dependant.dependencies]
        assert checker in calls, f"{route.path} sin control de rol"

    for role in (UserRole.ADMIN, UserRole.ADMIN_MATRIZ, UserRole.ADMIN_SUCURSAL, UserRole.CAJERO):
        with pytest.raises(HTTPException) as exc:
            await checker(current_user=SimpleNamespace(role=role))
        assert exc.value.status_code == 403
    for role in (UserRole.SUPERADMIN, UserRole.SUPERADMIN_STAFF):
        user = SimpleNamespace(role=role)
        assert await checker(current_user=user) is user
