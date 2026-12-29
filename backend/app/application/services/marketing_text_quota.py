"""Tope diario para la generación de textos (guiones y prompts) del Estudio de Marketing."""
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from app.core.config import BUSINESS_TIMEZONE, settings
from app.domain.models.marketing import PLATFORM_SCOPE
from app.domain.repositories.marketing_production_repository import ClipRepository, MarketingLimitError
from app.domain.repositories.marketing_repository import MarketingContentGenerator, MarketingNotConfiguredError

USO_TEXTO = "texto"


class QuotaContentGenerator(MarketingContentGenerator):
    """Envuelve al generador real y reserva cupo ANTES de llamar (y gastar)."""

    def __init__(self, inner: MarketingContentGenerator, clips: ClipRepository):
        self.inner = inner
        self.clips = clips

    def missing_config(self) -> list[str]:
        return self.inner.missing_config()

    async def generate_json(self, prompt: str) -> dict[str, Any]:
        if faltan := self.missing_config():
            raise MarketingNotConfiguredError(faltan)
        fecha = datetime.now(ZoneInfo(BUSINESS_TIMEZONE)).strftime("%Y-%m-%d")
        limite = settings.MARKETING_MAX_TEXTS_PER_DAY
        if not await self.clips.reserve_quota(PLATFORM_SCOPE, fecha, USO_TEXTO, 1, limite):
            raise MarketingLimitError(
                f"Tope diario: ya se generaron {limite} textos hoy. "
                "Sube MARKETING_MAX_TEXTS_PER_DAY si necesitas más."
            )
        return await self.inner.generate_json(prompt)
