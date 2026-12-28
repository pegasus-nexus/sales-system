"""Generador de contenido de marketing usando Gemini (misma API key que el chatbot)."""
import asyncio
import json
import logging
import re
from typing import Any

from app.core.config import settings
from app.domain.repositories.marketing_repository import (
    MarketingContentGenerator,
    MarketingGenerationError,
)

logger = logging.getLogger(__name__)

DEFAULT_MODEL = "gemini-pro-latest"
TIMEOUT_S = 120.0
_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


def parse_json_response(text: str) -> dict[str, Any]:
    """Extrae el objeto JSON de la respuesta del modelo (tolera bloques ```json)."""
    cleaned = _FENCE.sub("", text.strip()).strip()
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start == -1 or end <= start:
        raise MarketingGenerationError("La IA no devolvió un JSON válido.")
    try:
        data = json.loads(cleaned[start : end + 1])
    except json.JSONDecodeError as exc:
        raise MarketingGenerationError("La IA devolvió un JSON mal formado.") from exc
    if not isinstance(data, dict):
        raise MarketingGenerationError("La IA no devolvió un objeto JSON.")
    return data


class GeminiMarketingGenerator(MarketingContentGenerator):
    def missing_config(self) -> list[str]:
        return [] if settings.GEMINI_API_KEY else ["GEMINI_API_KEY"]

    async def generate_json(self, prompt: str) -> dict[str, Any]:
        api_key = settings.GEMINI_API_KEY
        if not api_key:
            raise MarketingGenerationError("GEMINI_API_KEY no está configurada en el servidor.")

        from langchain_google_genai import ChatGoogleGenerativeAI

        llm = ChatGoogleGenerativeAI(
            model=settings.MARKETING_GEMINI_MODEL or DEFAULT_MODEL,
            temperature=0.8,
            google_api_key=api_key,
            max_retries=2,  # intentos en total; por defecto son 6
            timeout=TIMEOUT_S,
        )
        try:
            response = await asyncio.wait_for(llm.ainvoke(prompt), TIMEOUT_S)
        except Exception as exc:  # errores de red / cuota del proveedor
            # Solo en logs del servidor (privados): el motivo real que da Google.
            # El mensaje del proveedor no incluye la API key.
            logger.warning(
                "Gemini falló (modelo=%s): %s: %s",
                settings.MARKETING_GEMINI_MODEL or DEFAULT_MODEL,
                type(exc).__name__,
                str(exc)[:500],
            )
            raise MarketingGenerationError(f"Error al llamar a Gemini: {type(exc).__name__}") from exc

        content = response.content
        if isinstance(content, list):  # algunos modelos devuelven partes
            content = "".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in content)
        return parse_json_response(str(content))
