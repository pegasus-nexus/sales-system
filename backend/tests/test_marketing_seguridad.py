"""Regresiones de la auditoría de seguridad del Estudio de Marketing.

Sin MongoDB, Gemini ni Cloudinary. El límite de subida se prueba con un uvicorn local.
"""
import asyncio
import io
import sys
from datetime import UTC, datetime
from types import SimpleNamespace

import httpx
import pytest
import uvicorn

from app.api.v1.endpoints import marketing
from app.api.v1.endpoints import marketing_produccion as prod
from app.application.services import marketing_text_quota as cupo
from app.application.services.marketing_service import MarketingNotFoundError, MarketingService
from app.core.config import settings
from app.domain.models.marketing import PLATFORM_SCOPE
from app.domain.repositories.marketing_production_repository import MarketingConflictError, MarketingLimitError
from app.domain.repositories.marketing_repository import (
    MarketingContentGenerator,
    MarketingGenerationError,
    MarketingNotConfiguredError,
)
from app.infrastructure.ai import gemini_marketing_generator as texto
from app.infrastructure.ai import gemini_omni_video_generator as gemini
from app.infrastructure.core.observability import init_sentry
from app.infrastructure.storage import cloudinary_media_storage as almacen
from tests.test_marketing_produccion import (  # noqa: F401  (beanie_sin_red es autouse)
    FakeClips,
    FakeStorage,
    _drain,
    _service,
    _video,
    beanie_sin_red,
)
from tests.test_marketing_produccion_adaptadores import (  # noqa: F401  (fixtures)
    api_gemini,
    cloudinary_falso,
)
from tests.test_marketing_produccion_http import MP4, _app, _cliente, sin_rate_limit  # noqa: F401
from tests.test_marketing_service import FLOW_OK


class FakeText(MarketingContentGenerator):
    async def generate_json(self, prompt):
        return {}


class GuionesFalsos:
    """MarketingService mínimo sobre el mismo repositorio de videos."""

    def __init__(self, svc):
        self.svc = svc

    async def get_video(self, video_id):
        video = await self.svc.videos.get_video(video_id, PLATFORM_SCOPE)
        if video is None:
            raise MarketingNotFoundError("Video no encontrado")
        return video

    async def delete_video(self, video_id):
        await self.get_video(video_id)
        self.svc.videos.video = None


# ---- Id en mayúsculas ----
async def test_id_en_mayusculas_no_duplica_clips_ni_esquiva_el_borrado():
    video = _video()
    video.id = type(video.id)("65aabbccddeeff0011223344")
    svc, spawned = _service(video)
    app = _app(svc, extra={marketing.get_marketing_service: lambda: GuionesFalsos(svc)})
    url = f"/marketing/videos/{str(video.id).upper()}"
    async with _cliente(app) as http:
        for _ in range(2):
            r = await http.post(f"{url}/produccion")
            assert r.status_code == 200 and len(r.json()) == 3
        assert len(svc.clips.clips) == 3 and len(spawned) == 2
        assert (await http.delete(url)).status_code == 409
        await _drain(spawned)
        assert (await http.delete(url)).status_code == 204
    assert svc.clips.clips == {} and svc.storage.deleted == [f"pegasus-marketing/{video.id}"]


# ---- Tope y plazo de los textos ----
async def test_tope_diario_de_textos_corta_antes_de_llamar(monkeypatch):
    monkeypatch.setattr(settings, "MARKETING_MAX_TEXTS_PER_DAY", 1)
    llamadas = []

    class Gen(FakeText):
        async def generate_json(self, prompt):
            llamadas.append(prompt)
            return {}

    gen = cupo.QuotaContentGenerator(Gen(), FakeClips())
    await gen.generate_json("a")
    with pytest.raises(MarketingLimitError, match="Tope diario"):
        await gen.generate_json("b")
    assert llamadas == ["a"]


async def test_tope_de_textos_responde_429_y_esta_conectado():
    svc, _ = _service(_video())
    assert isinstance(marketing.get_marketing_service().generator, cupo.QuotaContentGenerator)

    class SinCupo:
        async def generate_script(self, *a):
            raise MarketingLimitError("Tope diario")

    app = _app(svc, extra={marketing.get_marketing_service: lambda: SinCupo()})
    ruta = next(r.path for r in marketing.router.routes if r.endpoint is marketing.generar_guion)
    async with _cliente(app) as http:
        assert (await http.post(ruta, json={})).status_code == 429


async def test_gemini_colgado_se_corta(monkeypatch):
    opciones = {}

    class LLM:
        def __init__(self, **kw):
            opciones.update(kw)

        async def ainvoke(self, prompt):
            await asyncio.sleep(30)

    monkeypatch.setitem(sys.modules, "langchain_google_genai", SimpleNamespace(ChatGoogleGenerativeAI=LLM))
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "falsa")
    monkeypatch.setattr(texto, "TIMEOUT_S", 0.05)
    with pytest.raises(MarketingGenerationError):
        await texto.GeminiMarketingGenerator().generate_json("x")
    assert opciones["max_retries"] == 2 and opciones["timeout"] == 0.05


# ---- Borrado, prompts nuevos y archivos por intento ----
async def test_borrar_y_producir_a_la_vez_no_paga_clips_huerfanos():
    video = _video()
    svc, spawned = _service(video)
    vid = str(video.id)

    async def borrar():
        await asyncio.sleep(0)
        svc.videos.video = None

    res = await asyncio.gather(
        svc.delete_video(vid, borrar), svc.start_production(vid, None), return_exceptions=True
    )
    assert res[0] is None and isinstance(res[1], Exception)
    assert spawned == [] and svc.clips.usage == [] and svc.clips.clips == {}


async def test_no_se_borra_un_video_mientras_se_sube_un_clip():
    entro, seguir = asyncio.Event(), asyncio.Event()

    class Lento(FakeStorage):
        async def upload_video(self, data, public_id):
            entro.set()
            await seguir.wait()
            return await super().upload_video(data, public_id)

    video = _video()
    svc, spawned = _service(video)
    clips = await svc.start_production(str(video.id), None)
    await _drain(spawned)
    svc.storage = Lento()
    subida = asyncio.create_task(svc.upload_clip(str(video.id), str(clips[1].id), b"x"))
    await entro.wait()
    try:
        with pytest.raises(MarketingConflictError):
            await svc.delete_video(str(video.id), lambda: pytest.fail("no debe borrar"))
    finally:
        seguir.set()
        await subida


async def test_prompts_nuevos_quitan_el_final_y_no_pisan_cambios():
    video = _video()
    video.final_url, video.final_generado_at, video.estado = "https://cdn/viejo", datetime.now(UTC), "PRODUCIDO"
    svc, _ = _service(video)

    class Repo:
        get_video, save_video = svc.videos.get_video, svc.videos.save_video

        async def get_brand(self, scope):
            return None

    class Gen:
        async def generate_json(self, prompt):
            svc.videos.video = video.model_copy(update={"titulo": "Cambiado mientras tanto"})
            return FLOW_OK

    nuevo = await MarketingService(Repo(), Gen()).generate_flow_package(str(video.id))
    assert nuevo.final_url is None and nuevo.final_generado_at is None
    assert (nuevo.estado, nuevo.titulo) == ("FLOW_LISTO", "Cambiado mientras tanto")


async def test_cada_intento_guarda_su_propio_archivo():
    video = _video()
    svc, spawned = _service(video)
    clips = await svc.start_production(str(video.id), None)
    await _drain(spawned)
    primero = clips[0].public_id
    await svc.upload_clip(str(video.id), str(clips[0].id), b"x")
    assert clips[0].public_id != primero


async def test_borrado_en_cloudinary_invalida_la_cdn(cloudinary_falso):  # noqa: F811
    opciones = {}
    cloudinary_falso.setattr(
        almacen.cloudinary.api, "delete_resources_by_prefix", lambda p, **kw: opciones.update(kw)
    )
    await almacen.CloudinaryMediaStorage().delete_folder("pegasus-marketing/abc")
    assert opciones["invalidate"] is True


# ---- Memoria y límite de subida ----
async def test_subida_manual_se_envia_por_partes(cloudinary_falso):  # noqa: F811
    lecturas = []

    class Archivo(io.BytesIO):
        def read(self, n=-1):
            lecturas.append(n)
            return super().read(n)

    def parte(file, http_headers, options):
        return {"public_id": options["public_id"], "secure_url": "https://cdn/x.mp4"}

    cloudinary_falso.setattr(almacen, "CHUNK_BYTES", 4)
    cloudinary_falso.setattr(almacen.cloudinary.uploader, "_upload_large_part_with_auth_retry", parte)
    media = await almacen.CloudinaryMediaStorage().upload_video(Archivo(b"0" * 10), "a/b")
    assert media.public_id == "a/b" and lecturas == [4, 4, 4, 4]


async def test_respuesta_enorme_de_gemini_se_corta_sin_leerla_entera(api_gemini, monkeypatch):  # noqa: F811
    monkeypatch.setattr(gemini, "MAX_BYTES", 1024)
    leidos = []

    async def cuerpo():
        for _ in range(100):
            leidos.append(1)
            yield b"0" * (256 * 1024)

    api_gemini(lambda r: httpx.Response(200, content=cuerpo()))
    with pytest.raises(MarketingGenerationError, match="demasiado grande"):
        await gemini.GeminiOmniVideoGenerator(timeout_s=1).generate_clip("x")
    assert len(leidos) < 10


async def test_content_length_falso_con_chunked_se_corta(monkeypatch):
    """Petición cruda contra uvicorn: Content-Length: 1 junto a Transfer-Encoding: chunked."""
    monkeypatch.setattr(prod, "MAX_UPLOAD_BYTES", 1000)
    monkeypatch.setattr(prod, "MARGEN_MULTIPART", 1000)
    svc, _ = _service(_video())
    server = uvicorn.Server(uvicorn.Config(_app(svc), host="127.0.0.1", port=0, log_level="critical", lifespan="off"))
    tarea = asyncio.create_task(server.serve())
    try:
        async with asyncio.timeout(10):
            while not server.started:
                await asyncio.sleep(0.01)
            puerto = server.servers[0].sockets[0].getsockname()[1]
            cuerpo = (
                b'--b\r\nContent-Disposition: form-data; name="archivo"; filename="a.mp4"\r\n'
                b"Content-Type: video/mp4\r\n\r\n" + MP4 + b"0" * 5000 + b"\r\n--b--\r\n"
            )
            lector, escritor = await asyncio.open_connection("127.0.0.1", puerto)
            escritor.write(
                b"POST /marketing/videos/v/clips/c/archivo HTTP/1.1\r\nHost: x\r\nContent-Length: 1\r\n"
                b"Transfer-Encoding: chunked\r\nContent-Type: multipart/form-data; boundary=b\r\n\r\n"
                + f"{len(cuerpo):x}\r\n".encode() + cuerpo + b"\r\n0\r\n\r\n"
            )
            linea = await lector.readline()
            escritor.close()
    finally:
        server.should_exit = True
        await tarea
    assert b" 413 " in linea and svc.storage.uploads == []


# ---- Sin claves: avisa y no gasta ----
async def test_sin_claves_avisa_sin_gastar_cupo(monkeypatch):
    for clave in ("GEMINI_API_KEY", "CLOUDINARY_CLOUD_NAME", "CLOUDINARY_API_KEY", "CLOUDINARY_API_SECRET"):
        monkeypatch.setattr(settings, clave, "")
    video = _video()
    svc, spawned = _service(video)
    svc.generator, svc.storage = gemini.GeminiOmniVideoGenerator(), almacen.CloudinaryMediaStorage()
    async with _cliente(_app(svc)) as http:
        uso = (await http.get("/marketing/uso")).json()
        r = await http.post(f"/marketing/videos/{video.id}/produccion")
    assert uso["faltan_ia"] == ["GEMINI_API_KEY"] and len(uso["faltan_almacenamiento"]) == 3
    assert r.status_code == 409 and "GEMINI_API_KEY" in r.json()["detail"]
    assert spawned == [] and svc.clips.quota == {} and svc.clips.clips == {}

    clips = FakeClips()
    with pytest.raises(MarketingNotConfiguredError):
        await cupo.QuotaContentGenerator(texto.GeminiMarketingGenerator(), clips).generate_json("x")
    assert clips.quota == {}


# ---- Sentry ----
def test_sentry_no_envia_variables_locales(monkeypatch):
    opciones = {}
    monkeypatch.setitem(sys.modules, "sentry_sdk", SimpleNamespace(init=lambda **kw: opciones.update(kw)))
    init_sentry("https://k@example.invalid/1", "production")
    assert opciones["include_local_variables"] is False and opciones["send_default_pii"] is False
    assert opciones["traces_sample_rate"] == 0.2
