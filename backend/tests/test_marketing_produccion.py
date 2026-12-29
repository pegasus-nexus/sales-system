"""Producción de video del Estudio de Marketing: servicio con fakes en memoria.

No requiere MongoDB, GEMINI_API_KEY ni Cloudinary.
"""
import base64
from datetime import UTC, datetime, timedelta

import pytest
from beanie import PydanticObjectId, init_beanie
from fastapi.routing import APIRoute
from motor.motor_asyncio import AsyncIOMotorClient

from app.api.v1.endpoints import marketing_produccion as prod_endpoints
from app.api.v1.endpoints.marketing_produccion import looks_like_video
from app.application.services.marketing_production_service import (
    MarketingNotFound,
    MarketingProductionService,
    build_timeline,
)
from app.core.config import settings
from app.domain.models.marketing import (
    PLATFORM_SCOPE,
    MarketingBrand,
    MarketingClip,
    MarketingUsage,
    MarketingVideo,
)
from app.domain.models.user import UserRole
from app.domain.repositories.marketing_production_repository import (
    ClipRepository,
    MarketingConflictError,
    MarketingLimitError,
    MediaStorage,
    StoredMedia,
    VideoClipGenerator,
)
from app.domain.repositories.marketing_repository import MarketingGenerationError
from app.infrastructure.ai.gemini_omni_video_generator import build_request, find_video_part, is_trusted_google_uri
from app.infrastructure.storage.cloudinary_media_storage import concat_transformation


class _OfflineDB:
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
    client = AsyncIOMotorClient("mongodb://127.0.0.1:1", serverSelectionTimeoutMS=1)
    await init_beanie(
        database=_OfflineDB(client["marketing_prod_unit"]),
        document_models=[MarketingBrand, MarketingVideo, MarketingClip, MarketingUsage],
        skip_indexes=True,
    )
    yield
    client.close()


PAQUETE = {
    "bloque_estilo": "Warm cinematic, vertical 9:16",
    "personajes": [{"id": "PERSON_A", "descripcion": "shop owner, 40s"}],
    "clips": [
        {"n": 2, "escena": 3, "prompt": "owner smiles"},
        {"n": 1, "escena": 1, "prompt": "owner worried at counter"},
    ],
    "grabaciones": [{"escena": 2, "que_grabar": "POS cierre de caja", "duracion": "6 s"}],
}


class FakeVideos:
    def __init__(self, video: MarketingVideo | None):
        self.video = video

    async def get_video(self, video_id, scope):
        if self.video and str(self.video.id) == video_id and scope == PLATFORM_SCOPE:
            return self.video
        return None

    async def save_video(self, video):
        self.video = video
        return video


class FakeClips(ClipRepository):
    def __init__(self):
        self.clips: dict[str, MarketingClip] = {}
        self.usage: list[MarketingUsage] = []
        self.quota: dict = {}

    async def list_clips(self, video_id, scope):
        return sorted((c for c in self.clips.values() if c.video_id == video_id and c.tenant_id == scope), key=lambda c: c.orden)

    async def get_clip(self, clip_id, video_id, scope):
        c = self.clips.get(clip_id)
        return c if c and c.video_id == video_id and c.tenant_id == scope else None

    async def replace_clips(self, video_id, scope, clips):
        await self.delete_clips(video_id, scope)
        for c in clips:
            c.id = PydanticObjectId()
            self.clips[str(c.id)] = c
        return await self.list_clips(video_id, scope)

    async def claim_clip(self, clip_id, scope, from_states, updates):
        c = self.clips.get(clip_id)
        if not c or c.tenant_id != scope or c.estado not in from_states:
            return False
        for k, v in updates.items():
            setattr(c, k, v)
        c.intentos += 1
        return True

    async def update_attempt(self, clip_id, scope, intento, from_states, updates):
        c = self.clips.get(clip_id)
        if not c or c.tenant_id != scope or c.intentos != intento or c.estado not in from_states:
            return False
        for k, v in updates.items():
            setattr(c, k, v)
        return True

    async def delete_clips(self, video_id, scope):
        for k in [k for k, c in self.clips.items() if c.video_id == video_id]:
            del self.clips[k]

    async def add_usage(self, usage):
        self.usage.append(usage)

    async def usage_on(self, scope, fecha, tipo):
        return self.quota.get((scope, fecha, tipo), 0)

    async def reserve_quota(self, scope, fecha, tipo, cantidad, limite):
        key = (scope, fecha, tipo)
        if self.quota.get(key, 0) + cantidad > limite:
            return False
        self.quota[key] = self.quota.get(key, 0) + cantidad
        return True

    async def release_quota(self, scope, fecha, tipo, cantidad):
        self.quota[(scope, fecha, tipo)] -= cantidad


class FakeGenerator(VideoClipGenerator):
    model_name = "fake-omni"

    def __init__(self, fail: bool = False):
        self.fail = fail
        self.prompts: list[str] = []

    async def generate_clip(self, prompt):
        self.prompts.append(prompt)
        if self.fail:
            raise MarketingGenerationError("Gemini rechazó la generación (HTTP 400).")
        return b"\x00\x00\x00\x18ftypmp42"


class FakeStorage(MediaStorage):
    def __init__(self):
        self.uploads: list[str] = []
        self.deleted: list[str] = []

    async def upload_video(self, data, public_id):
        self.uploads.append(public_id)
        return StoredMedia(public_id=public_id, url=f"https://cdn/{public_id}.mp4")

    def build_concat_url(self, public_ids):
        return "https://cdn/final?" + "+".join(public_ids)

    async def delete_folder(self, folder):
        self.deleted.append(folder)


def _video(paquete=PAQUETE) -> MarketingVideo:
    return MarketingVideo(
        id=PydanticObjectId(), fecha="2026-12-21", pilar="Dolor", tema="caja", titulo="T",
        guion={}, paquete_flow=paquete,
    )


def _service(video=None, gen=None):
    spawned: list = []
    svc = MarketingProductionService(
        FakeVideos(video), FakeClips(), gen or FakeGenerator(), FakeStorage(), spawn=spawned.append
    )
    return svc, spawned


async def _drain(spawned: list):
    while spawned:
        await spawned.pop(0)


# ---- Línea de tiempo ----
def test_timeline_ordena_por_escena_e_incluye_estilo():
    clips = build_timeline(_video())
    assert [(c.escena, c.tipo) for c in clips] == [(1, "IA"), (2, "PANTALLA"), (3, "IA")]
    assert [c.orden for c in clips] == [1, 2, 3]
    assert "Warm cinematic" in clips[0].prompt and "PERSON_A" in clips[0].prompt
    assert clips[0].prompt.endswith("owner worried at counter")
    assert all(c.tenant_id == PLATFORM_SCOPE for c in clips)


def test_timeline_limita_segmentos():
    paquete = {**PAQUETE, "clips": [{"n": i, "escena": i, "prompt": "x"} for i in range(50)], "grabaciones": []}
    assert len(build_timeline(_video(paquete))) == 20


# ---- Producción ----
async def test_produccion_genera_clips_ia_y_registra_uso():
    video = _video()
    svc, spawned = _service(video)
    clips = await svc.start_production(str(video.id), "admin@x")
    assert [c.estado for c in clips] == ["GENERANDO", "PENDIENTE", "GENERANDO"]
    assert len(svc.clips.usage) == 2 and svc.clips.usage[0].usuario == "admin@x"

    await _drain(spawned)
    clips = await svc.list_clips(str(video.id))
    assert [c.estado for c in clips] == ["LISTO", "PENDIENTE", "LISTO"]
    assert all(pid.startswith(f"pegasus-marketing/{video.id}/") for pid in svc.storage.uploads)


async def test_produccion_sin_prompts_es_conflicto():
    video = _video(paquete=None)
    svc, _ = _service(video)
    with pytest.raises(MarketingConflictError):
        await svc.start_production(str(video.id), None)


async def test_video_inexistente():
    svc, _ = _service(None)
    with pytest.raises(MarketingNotFound):
        await svc.list_clips(str(PydanticObjectId()))


async def test_tope_diario_bloquea_antes_de_gastar(monkeypatch):
    monkeypatch.setattr(settings, "MARKETING_MAX_CLIPS_PER_DAY", 1)
    video = _video()
    svc, spawned = _service(video)
    with pytest.raises(MarketingLimitError):
        await svc.start_production(str(video.id), None)
    assert spawned == [] and svc.clips.usage == []


async def test_error_del_proveedor_queda_en_el_clip_y_se_puede_reintentar():
    video = _video()
    svc, spawned = _service(video, FakeGenerator(fail=True))
    await svc.start_production(str(video.id), None)
    await _drain(spawned)
    clips = await svc.list_clips(str(video.id))
    ia = [c for c in clips if c.tipo == "IA"]
    assert all(c.estado == "ERROR" and "HTTP 400" in c.error for c in ia)

    svc.generator.fail = False
    clip = await svc.regenerate_clip(str(video.id), str(ia[0].id), "new prompt", None)
    assert clip.estado == "GENERANDO" and clip.prompt == "new prompt"
    await _drain(spawned)
    assert (await svc.clips.get_clip(str(ia[0].id), str(video.id), PLATFORM_SCOPE)).estado == "LISTO"


async def test_no_se_lanza_dos_veces_el_mismo_clip_y_devuelve_el_cupo():
    video = _video()
    svc, spawned = _service(video)
    clips = await svc.start_production(str(video.id), None)
    assert await svc.clips.usage_on(PLATFORM_SCOPE, svc._hoy(), "clip_video") == 2
    with pytest.raises(MarketingConflictError):
        await svc.regenerate_clip(str(video.id), str(clips[0].id), None, None)
    assert await svc.clips.usage_on(PLATFORM_SCOPE, svc._hoy(), "clip_video") == 2
    await _drain(spawned)


async def test_clip_colgado_pasa_a_error():
    video = _video()
    svc, spawned = _service(video)
    clips = await svc.start_production(str(video.id), None)
    clips[0].started_at = datetime.now(UTC) - timedelta(minutes=30)
    clips = await svc.list_clips(str(video.id))
    assert clips[0].estado == "ERROR"
    for coro in spawned:
        coro.close()


async def test_grabacion_no_se_genera_se_sube():
    video = _video()
    svc, spawned = _service(video)
    clips = await svc.start_production(str(video.id), None)
    pantalla = next(c for c in clips if c.tipo == "PANTALLA")
    with pytest.raises(MarketingConflictError):
        await svc.regenerate_clip(str(video.id), str(pantalla.id), None, None)
    subido = await svc.upload_clip(str(video.id), str(pantalla.id), b"data")
    assert subido.estado == "LISTO" and subido.url
    await _drain(spawned)


# ---- Video final ----
async def test_final_exige_segmentos_listos_u_omitidos():
    video = _video()
    svc, spawned = _service(video)
    clips = await svc.start_production(str(video.id), None)
    await _drain(spawned)
    with pytest.raises(MarketingConflictError, match="Faltan segmentos: 2"):
        await svc.assemble_final(str(video.id))

    pantalla = next(c for c in clips if c.tipo == "PANTALLA")
    await svc.set_omitido(str(video.id), str(pantalla.id), True)
    final = await svc.assemble_final(str(video.id))
    assert final.final_url.startswith("https://cdn/final?") and final.estado == "PRODUCIDO"
    assert str(pantalla.id) not in final.final_url


async def test_reset_bloqueado_mientras_genera_y_borrado_limpia():
    video = _video()
    svc, spawned = _service(video)
    await svc.start_production(str(video.id), None)
    with pytest.raises(MarketingConflictError):
        await svc.reset_timeline(str(video.id))
    await _drain(spawned)
    await svc.reset_timeline(str(video.id))
    assert await svc.clips.list_clips(str(video.id), PLATFORM_SCOPE) == []
    await svc.delete_media(str(video.id))
    assert svc.storage.deleted == [f"pegasus-marketing/{video.id}"]


# ---- Adaptadores (sin red) ----
def test_respuesta_de_gemini_con_video_inline():
    payload = {"steps": [{"type": "model_output", "content": [
        {"type": "text", "text": "ok"},
        {"type": "video", "mime_type": "video/mp4", "data": base64.b64encode(b"mp4").decode()},
    ]}]}
    assert find_video_part(payload)["mime_type"] == "video/mp4"
    assert find_video_part({"steps": []}) is None


def test_peticion_a_gemini_es_vertical_y_acotada(monkeypatch):
    monkeypatch.setattr(settings, "MARKETING_VIDEO_SECONDS", 99)
    monkeypatch.setattr(settings, "MARKETING_VIDEO_RESOLUTION", "4k")
    fmt = build_request("hola")["response_format"]
    assert fmt == {"type": "video", "aspect_ratio": "9:16", "duration": "15s", "resolution": "720p"}


def test_concatenacion_cloudinary():
    steps = concat_transformation(["f/a", "f/b"])
    assert steps[1]["overlay"] == "video:f:b" and steps[1]["flags"] == "splice"
    assert steps[2] == {"flags": "layer_apply"}


def test_firma_de_video():
    assert looks_like_video(b"\x00\x00\x00\x18ftypmp42")
    assert looks_like_video(b"\x1a\x45\xdf\xa3....")
    assert not looks_like_video(b"<html><script>")


def test_endpoints_de_produccion_solo_saas():
    """Todas las rutas exigen SUPERADMIN o SUPERADMIN_STAFF."""
    rutas = [r for r in prod_endpoints.router.routes if isinstance(r, APIRoute)]
    assert len(rutas) == 7
    for ruta in rutas:
        roles = None
        for dep in ruta.dependant.dependencies:
            closure = getattr(dep.call, "__closure__", None) or ()
            for cell in closure:
                val = cell.cell_contents
                if isinstance(val, (list, tuple)) and val and all(isinstance(x, UserRole) for x in val):
                    roles = set(val)
        assert roles == {UserRole.SUPERADMIN, UserRole.SUPERADMIN_STAFF}, ruta.path


def test_la_key_solo_viaja_a_google():
    assert is_trusted_google_uri("https://generativelanguage.googleapis.com/v1beta/files/x:download")
    assert not is_trusted_google_uri("http://generativelanguage.googleapis.com/x")
    assert not is_trusted_google_uri("https://googleapis.com.evil.io/x")
    assert not is_trusted_google_uri("https://169.254.169.254/latest")


async def test_video_borrado_durante_la_generacion_no_sube_archivo():
    video = _video()
    svc, spawned = _service(video)
    await svc.start_production(str(video.id), None)
    await svc.clips.delete_clips(str(video.id), PLATFORM_SCOPE)
    await _drain(spawned)
    assert svc.storage.uploads == []
