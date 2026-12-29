"""Adaptadores de la producción de video: Gemini, Cloudinary y repositorio Mongo.

Todo simulado: sin red, sin credenciales reales y sin MongoDB.
"""
import base64
from types import SimpleNamespace

import httpx
import pytest
from pymongo.errors import DuplicateKeyError

from app.core.config import settings
from app.domain.models.marketing import MarketingClip
from app.domain.repositories.marketing_repository import MarketingGenerationError
from app.infrastructure.ai import gemini_omni_video_generator as gemini
from app.infrastructure.repositories.mongo_marketing_clip_repository import (
    MongoMarketingClipRepository,
)
from app.infrastructure.storage import cloudinary_media_storage as almacen
from tests.test_marketing_produccion import beanie_sin_red  # noqa: F401  (autouse)

KEY = "clave-falsa-de-prueba"
URI = "https://generativelanguage.googleapis.com/v1beta/files/x:download"


@pytest.fixture
def api_gemini(monkeypatch):
    """Instala un transporte HTTP simulado y devuelve las peticiones recibidas."""
    monkeypatch.setattr(settings, "GEMINI_API_KEY", KEY)
    cliente_real = httpx.AsyncClient

    def instalar(handler):
        vistas: list[httpx.Request] = []

        def registrar(request):
            vistas.append(request)
            return handler(request)

        monkeypatch.setattr(
            gemini.httpx, "AsyncClient",
            lambda **kw: cliente_real(transport=httpx.MockTransport(registrar), **kw),
        )
        return vistas

    return instalar


async def _generar():
    return await gemini.GeminiOmniVideoGenerator(timeout_s=1).generate_clip("hola")


def _video_por_uri(uri):
    return {"output": [{"type": "video", "uri": uri}]}


async def test_video_inline_y_la_key_no_va_en_la_url(api_gemini):
    data = base64.b64encode(b"mp4").decode()
    vistas = api_gemini(lambda r: httpx.Response(200, json={"o": {"type": "video", "data": data}}))
    assert await _generar() == b"mp4"
    assert KEY not in str(vistas[0].url) and vistas[0].headers["x-goog-api-key"] == KEY


async def test_sin_api_key_no_llama_al_proveedor(api_gemini, monkeypatch):
    vistas = api_gemini(lambda r: httpx.Response(200))
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "")
    with pytest.raises(MarketingGenerationError, match="GEMINI_API_KEY"):
        await _generar()
    assert vistas == []


@pytest.mark.parametrize("respuesta, mensaje", [
    (httpx.Response(429, text="quota"), "HTTP 429"),
    (httpx.Response(500, text="boom"), "HTTP 500"),
    (httpx.Response(200, json={"steps": []}), "no devolvió un video"),
    (httpx.Response(200, json={"v": {"type": "video", "data": ""}}), "no devolvió un video"),
])
async def test_respuestas_de_error_del_proveedor(api_gemini, respuesta, mensaje):
    api_gemini(lambda r: respuesta)
    with pytest.raises(MarketingGenerationError, match=mensaje):
        await _generar()


async def test_timeout_al_pedir_la_generacion(api_gemini):
    def handler(request):
        raise httpx.ReadTimeout("lento", request=request)

    api_gemini(handler)
    with pytest.raises(MarketingGenerationError, match="conectar"):
        await _generar()


async def test_uri_ajena_no_recibe_la_key(api_gemini):
    vistas = api_gemini(lambda r: httpx.Response(200, json=_video_por_uri("https://evil.example/x")))
    with pytest.raises(MarketingGenerationError, match="no válida"):
        await _generar()
    assert len(vistas) == 1


async def test_descarga_no_sigue_redirecciones(api_gemini):
    def handler(request):
        if request.method == "POST":
            return httpx.Response(200, json=_video_por_uri(URI))
        return httpx.Response(302, headers={"location": "https://evil.example/x"})

    vistas = api_gemini(handler)
    with pytest.raises(MarketingGenerationError, match="descargar"):
        await _generar()
    assert len(vistas) == 2


async def test_descarga_mayor_al_limite(api_gemini, monkeypatch):
    monkeypatch.setattr(gemini, "MAX_BYTES", 500)
    api_gemini(lambda r: httpx.Response(200, json=_video_por_uri(URI)) if r.method == "POST"
               else httpx.Response(200, content=b"0" * 501))
    with pytest.raises(MarketingGenerationError, match="demasiado grande"):
        await _generar()


# ---- Contrato: todo fallo del proveedor debe salir como MarketingGenerationError ----
@pytest.mark.parametrize("respuesta", [
    httpx.Response(200, text="<html>no es json</html>"),
    httpx.Response(200, json={"v": {"type": "video", "data": "abc"}}),
], ids=["no_json", "base64_roto"])
async def test_respuesta_malformada(api_gemini, respuesta):
    api_gemini(lambda r: respuesta)
    with pytest.raises(MarketingGenerationError):
        await _generar()


async def test_timeout_durante_la_descarga(api_gemini):
    def handler(request):
        if request.method == "POST":
            return httpx.Response(200, json=_video_por_uri(URI))
        raise httpx.ReadTimeout("lento", request=request)

    api_gemini(handler)
    with pytest.raises(MarketingGenerationError):
        await _generar()


# ---- Cloudinary ----
@pytest.fixture
def cloudinary_falso(monkeypatch):
    for nombre in ("CLOUDINARY_CLOUD_NAME", "CLOUDINARY_API_KEY", "CLOUDINARY_API_SECRET"):
        monkeypatch.setattr(settings, nombre, "falso")
    monkeypatch.setattr(almacen.cloudinary, "config", lambda **kw: None)
    return monkeypatch


async def test_cloudinary_sin_configurar(monkeypatch):
    monkeypatch.setattr(settings, "CLOUDINARY_API_SECRET", "")
    with pytest.raises(MarketingGenerationError, match="no está configurado"):
        await almacen.CloudinaryMediaStorage().upload_video(b"x", "p")


async def test_cloudinary_envuelve_el_fallo_sin_filtrar_detalles(cloudinary_falso):
    def falla(*a, **kw):
        raise RuntimeError("api_secret=abc")

    cloudinary_falso.setattr(almacen.cloudinary.uploader, "upload", falla)
    with pytest.raises(MarketingGenerationError) as exc:
        await almacen.CloudinaryMediaStorage().upload_video(b"x", "p")
    assert "abc" not in str(exc.value)


async def test_cloudinary_borra_solo_la_carpeta_del_video(cloudinary_falso):
    prefijos = []
    cloudinary_falso.setattr(
        almacen.cloudinary.api, "delete_resources_by_prefix", lambda p, **kw: prefijos.append(p)
    )
    await almacen.CloudinaryMediaStorage().delete_folder("pegasus-marketing/abc")
    assert prefijos == ["pegasus-marketing/abc/"]


# ---- Repositorio Mongo (colección simulada) ----
class Coleccion:
    def __init__(self, duplicado=False, modificados=1):
        self.llamadas, self.duplicado, self.modificados = [], duplicado, modificados

    async def update_one(self, filtro, cambios, **kw):
        self.llamadas.append((filtro, cambios))
        if self.duplicado:
            raise DuplicateKeyError("dup")
        return SimpleNamespace(modified_count=self.modificados)


async def test_cupo_atomico(monkeypatch):
    repo, col = MongoMarketingClipRepository(), Coleccion()
    monkeypatch.setattr(MongoMarketingClipRepository, "_quota", staticmethod(lambda: col))
    assert not await repo.reserve_quota("s", "f", "t", 21, 20)
    assert col.llamadas == []
    assert await repo.reserve_quota("s", "f", "t", 2, 20)
    assert col.llamadas[0][0] == {"_id": "s:f:t", "n": {"$lte": 18}}
    col.duplicado = True
    assert not await repo.reserve_quota("s", "f", "t", 2, 20)


async def test_claim_filtra_por_scope_y_estado(monkeypatch):
    repo, col = MongoMarketingClipRepository(), Coleccion(modificados=0)
    monkeypatch.setattr(MarketingClip, "get_pymongo_collection", classmethod(lambda cls: col))
    assert not await repo.claim_clip("id-invalido", "s", ("ERROR",), {})
    assert col.llamadas == []
    assert not await repo.claim_clip("a" * 24, "s", ("ERROR",), {"estado": "GENERANDO"})
    filtro, cambios = col.llamadas[0]
    assert filtro["tenant_id"] == "s" and filtro["estado"] == {"$in": ["ERROR"]}
    assert cambios["$inc"] == {"intentos": 1}
