"""Genera clips de video con Gemini Omni (Interactions API de Gemini).

Usa la misma GEMINI_API_KEY que el resto del sistema. La key viaja solo en el
header ``x-goog-api-key`` (nunca en la URL, para que no quede en logs).
"""
import base64
import json
import logging
from typing import Any

from urllib.parse import urlparse

import httpx

from app.core.config import settings
from app.domain.repositories.marketing_production_repository import VideoClipGenerator
from app.domain.repositories.marketing_repository import MarketingGenerationError

logger = logging.getLogger(__name__)

API_URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
ALLOWED_RESOLUTIONS = ("360p", "720p", "1080p")
MAX_BYTES = 64 * 1024 * 1024  # un clip de 15 s pesa mucho menos


def find_video_part(node: Any) -> dict[str, Any] | None:
    """Busca en la respuesta el primer bloque de video (``data`` base64 o ``uri``)."""
    if isinstance(node, dict):
        mime = str(node.get("mime_type") or node.get("mimeType") or "")
        if (node.get("type") == "video" or mime.startswith("video/")) and (node.get("data") or node.get("uri")):
            return node
        for value in node.values():
            found = find_video_part(value)
            if found:
                return found
    elif isinstance(node, list):
        for item in node:
            found = find_video_part(item)
            if found:
                return found
    return None


def is_trusted_google_uri(uri: str) -> bool:
    """La key solo se envía a hosts de Google por HTTPS (evita fuga/SSRF)."""
    try:
        parsed = urlparse(uri)
    except ValueError:
        return False
    host = (parsed.hostname or "").lower()
    return parsed.scheme == "https" and (host == "googleapis.com" or host.endswith(".googleapis.com"))


async def _read_capped(resp: httpx.Response, limite: int) -> bytes:
    """Lee por partes y corta al pasar el límite, sin cargar antes la respuesta entera."""
    chunks, total = [], 0
    async for chunk in resp.aiter_bytes():
        total += len(chunk)
        if total > limite:
            raise MarketingGenerationError("El video generado es demasiado grande.")
        chunks.append(chunk)
    return b"".join(chunks)


async def _download_capped(http: httpx.AsyncClient, uri: str, api_key: str) -> bytes:
    if not is_trusted_google_uri(uri):
        logger.warning("Gemini video: URI de descarga no confiable, ignorada")
        raise MarketingGenerationError("Gemini devolvió una dirección de descarga no válida.")
    async with http.stream("GET", uri, headers={"x-goog-api-key": api_key}, follow_redirects=False) as dl:
        if dl.status_code != 200:
            raise MarketingGenerationError("No se pudo descargar el video generado.")
        return await _read_capped(dl, MAX_BYTES)


def build_request(prompt: str) -> dict[str, Any]:
    seconds = min(max(int(settings.MARKETING_VIDEO_SECONDS or 8), 3), 15)
    resolution = settings.MARKETING_VIDEO_RESOLUTION
    if resolution not in ALLOWED_RESOLUTIONS:
        resolution = "720p"
    return {
        "model": settings.MARKETING_VIDEO_MODEL or "gemini-omni-1.2-flash",
        "input": prompt,
        "response_format": {
            "type": "video",
            "aspect_ratio": "9:16",
            "duration": f"{seconds}s",
            "resolution": resolution,
        },
        "store": False,
    }


class GeminiOmniVideoGenerator(VideoClipGenerator):
    def __init__(self, timeout_s: float = 600.0):
        self.timeout_s = timeout_s
        self.model_name = settings.MARKETING_VIDEO_MODEL or "gemini-omni-1.2-flash"

    def missing_config(self) -> list[str]:
        return [] if settings.GEMINI_API_KEY else ["GEMINI_API_KEY"]

    async def generate_clip(self, prompt: str) -> bytes:
        api_key = settings.GEMINI_API_KEY
        if not api_key:
            raise MarketingGenerationError("GEMINI_API_KEY no está configurada en el servidor.")
        headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}

        async with httpx.AsyncClient(timeout=self.timeout_s) as http:
            try:
                async with http.stream("POST", API_URL, json=build_request(prompt), headers=headers) as resp:
                    # base64 ocupa 4/3 del video; el margen cubre el resto del JSON.
                    cuerpo = await _read_capped(resp, MAX_BYTES * 4 // 3 + 1024 * 1024)
            except httpx.HTTPError as exc:
                logger.warning("Gemini video: error de red: %s", type(exc).__name__)
                raise MarketingGenerationError("No se pudo conectar con Gemini.") from exc
            if resp.status_code != 200:
                # Solo en logs privados del servidor; la respuesta de Google no incluye la key.
                logger.warning("Gemini video falló (HTTP %s): %s", resp.status_code, cuerpo[:500].decode(errors="replace"))
                raise MarketingGenerationError(f"Gemini rechazó la generación (HTTP {resp.status_code}).")

            try:
                payload = json.loads(cuerpo)
            except ValueError as exc:
                logger.warning("Gemini video: la respuesta no es JSON")
                raise MarketingGenerationError("Gemini devolvió una respuesta no válida.") from exc
            part = find_video_part(payload)
            if part is None:
                logger.warning("Gemini video: respuesta sin video: %s", cuerpo[:500].decode(errors="replace"))
                raise MarketingGenerationError("Gemini no devolvió un video (posible filtro de seguridad).")
            if part.get("data"):
                try:
                    data = base64.b64decode(part["data"])
                except (ValueError, TypeError) as exc:
                    raise MarketingGenerationError("Gemini devolvió un video dañado.") from exc
            else:
                try:
                    data = await _download_capped(http, str(part["uri"]), api_key)
                except httpx.HTTPError as exc:
                    logger.warning("Gemini video: error al descargar: %s", type(exc).__name__)
                    raise MarketingGenerationError("Se cortó la descarga del video generado.") from exc

        if not data or len(data) > MAX_BYTES:
            raise MarketingGenerationError("El video generado está vacío o es demasiado grande.")
        return data
