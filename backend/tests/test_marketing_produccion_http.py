"""Producción de video por HTTP: acceso por rol, validación de subida y códigos de error.

No requiere MongoDB: los servicios y el usuario autenticado se sustituyen.
"""
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.api.v1.endpoints import marketing, marketing_produccion as prod
from app.core.config import settings
from app.domain.models.user import UserRole
from app.domain.repositories.marketing_repository import MarketingGenerationError
from app.infrastructure.auth import get_current_active_user
from app.infrastructure.core.rate_limit import limiter
from tests.test_marketing_produccion import (  # noqa: F401  (beanie_sin_red es autouse)
    _drain,
    _service,
    _video,
    beanie_sin_red,
)

MP4 = b"\x00\x00\x00\x18ftypmp42" + b"0" * 32


class Usuario:
    def __init__(self, role):
        self.role, self.email, self.username = role, "u@x", "u"


@pytest.fixture(autouse=True)
def sin_rate_limit(monkeypatch):
    monkeypatch.setattr(limiter, "enabled", False)


def _app(svc, role=UserRole.SUPERADMIN, extra=None):
    app = FastAPI()
    app.state.limiter = limiter
    app.include_router(prod.router)
    app.include_router(marketing.router)
    app.dependency_overrides[prod.get_production_service] = lambda: svc
    if role is not None:
        app.dependency_overrides[get_current_active_user] = lambda: Usuario(role)
    app.dependency_overrides.update(extra or {})
    return app


def _cliente(app):
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def _rutas(v="v1", c="c1"):
    base = f"/marketing/videos/{v}"
    return [
        ("GET", "/marketing/uso", {}),
        ("GET", f"{base}/clips", {}),
        ("POST", f"{base}/produccion", {}),
        ("POST", f"{base}/clips/{c}/generar", {"json": {}}),
        ("POST", f"{base}/clips/{c}/archivo", {"files": {"archivo": ("a.mp4", MP4, "video/mp4")}}),
        ("PATCH", f"{base}/clips/{c}", {"json": {"omitido": True}}),
        ("POST", f"{base}/final", {}),
    ]


@pytest.mark.parametrize("role", [
    r for r in UserRole if r not in (UserRole.SUPERADMIN, UserRole.SUPERADMIN_STAFF)
])
async def test_usuarios_de_tenant_reciben_403_en_todas_las_rutas(role):
    video = _video()
    svc, spawned = _service(video)
    async with _cliente(_app(svc, role)) as http:
        for metodo, url, kw in _rutas(str(video.id)):
            assert (await http.request(metodo, url, **kw)).status_code == 403, url
    assert spawned == [] and svc.clips.usage == [] and svc.storage.uploads == []


async def test_sin_token_es_401():
    svc, _ = _service(_video())
    async with _cliente(_app(svc, role=None)) as http:
        for metodo, url, kw in _rutas():
            assert (await http.request(metodo, url, **kw)).status_code == 401, url


async def test_staff_saas_produce_sin_exponer_campos_internos():
    video = _video()
    svc, spawned = _service(video)
    async with _cliente(_app(svc, UserRole.SUPERADMIN_STAFF)) as http:
        r = await http.post(f"/marketing/videos/{video.id}/produccion")
    assert r.status_code == 200
    assert not {"tenant_id", "public_id"} & set(r.json()[0])
    await _drain(spawned)


async def test_codigos_de_error(monkeypatch):
    video = _video()
    svc, spawned = _service(video)
    base = f"/marketing/videos/{video.id}"
    async with _cliente(_app(svc)) as http:
        assert (await http.get("/marketing/videos/no-existe/clips")).status_code == 404
        assert (await http.post(f"{base}/final")).status_code == 409
        monkeypatch.setattr(settings, "MARKETING_MAX_CLIPS_PER_DAY", 0)
        assert (await http.post(f"{base}/produccion")).status_code == 429
        clip = next(c for c in svc.clips.clips.values() if c.tipo == "PANTALLA")

        async def falla(data, public_id):
            raise MarketingGenerationError("No se pudo guardar el video en Cloudinary.")

        monkeypatch.setattr(svc.storage, "upload_video", falla)
        r = await http.post(f"{base}/clips/{clip.id}/archivo", files={"archivo": ("a.mp4", MP4, "video/mp4")})
        assert r.status_code == 502
    assert spawned == []


@pytest.mark.parametrize("files, esperado", [
    ({"archivo": ("a.mp4", b"<html><script>alert(1)", "video/mp4")}, 415),
    ({"archivo": ("a.html", MP4, "text/html")}, 415),
    ({"otro": ("a.mp4", MP4, "video/mp4")}, 422),
])
async def test_subida_rechaza_archivos_invalidos(files, esperado):
    svc, _ = _service(_video())
    async with _cliente(_app(svc)) as http:
        r = await http.post("/marketing/videos/v/clips/c/archivo", files=files)
    assert r.status_code == esperado
    assert svc.storage.uploads == []


async def test_subida_demasiado_grande_es_413(monkeypatch):
    monkeypatch.setattr(prod, "MAX_UPLOAD_BYTES", 10)
    svc, _ = _service(_video())
    async with _cliente(_app(svc)) as http:
        r = await http.post(
            "/marketing/videos/v/clips/c/archivo",
            files={"archivo": ("a.mp4", b"0" * (2 * 1024 * 1024), "video/mp4")},
        )
    assert r.status_code == 413


# ---- Regenerar prompts ----
async def test_si_falla_la_regeneracion_de_prompts_se_conservan_los_clips():
    video = _video()
    svc, spawned = _service(video)
    await svc.start_production(str(video.id), None)
    await _drain(spawned)

    class MarketingQueFalla:
        async def get_video(self, video_id):
            return video

        async def generate_flow_package(self, video_id):
            raise MarketingGenerationError("Gemini no disponible")

    app = _app(svc, extra={marketing.get_marketing_service: lambda: MarketingQueFalla()})
    rutas = [r.path for r in marketing.router.routes if "flow" in r.path]
    assert len(rutas) == 1, rutas
    async with _cliente(app) as http:
        r = await http.post(rutas[0].replace("{video_id}", str(video.id)))
    assert r.status_code == 502
    assert len(await svc.clips.list_clips(str(video.id), svc.scope)) == 3
