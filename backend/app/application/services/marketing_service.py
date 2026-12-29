"""Estudio de Marketing: genera guiones diarios y paquetes para Google Flow.

Contenido interno de la plataforma: no lee ni escribe datos de ningún tenant.
"""
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from pydantic import ValidationError

from app.application.services.marketing_prompts import (
    DEFAULT_BRAND,
    DEFAULT_PILARES,
    build_flow_prompt,
    build_guion_prompt,
)
from app.core.config import BUSINESS_TIMEZONE
from app.domain.models.marketing import PLATFORM_SCOPE, MarketingBrand, MarketingVideo
from app.domain.repositories.marketing_repository import (
    MarketingContentGenerator,
    MarketingGenerationError,
    MarketingRepository,
)
from app.domain.schemas.marketing import GuionIA, MarcaUpdate, PaqueteFlowIA


class MarketingNotFoundError(Exception):
    pass


class MarketingService:
    def __init__(self, repo: MarketingRepository, generator: MarketingContentGenerator):
        self.repo = repo
        self.generator = generator
        self.scope = PLATFORM_SCOPE

    # ---- Marca ----
    async def get_brand(self) -> MarketingBrand:
        brand = await self.repo.get_brand(self.scope)
        return brand or MarketingBrand(tenant_id=self.scope, **DEFAULT_BRAND)

    async def update_brand(self, data: MarcaUpdate, user_email: str | None) -> MarketingBrand:
        brand = await self.get_brand()
        for key, value in data.model_dump().items():
            setattr(brand, key, value)
        brand.pilares = [p.strip() for p in data.pilares if p.strip()] or list(DEFAULT_PILARES)
        brand.tenant_id = self.scope
        brand.updated_at = datetime.now(UTC)
        brand.updated_by = user_email
        return await self.repo.save_brand(brand)

    # ---- Videos ----
    async def list_videos(self, limit: int = 50) -> list[MarketingVideo]:
        return await self.repo.list_videos(self.scope, limit)

    async def get_video(self, video_id: str) -> MarketingVideo:
        video = await self.repo.get_video(video_id, self.scope)
        if video is None:
            raise MarketingNotFoundError("Video no encontrado")
        return video

    @staticmethod
    def pick_pilar(pilares: list[str], recientes: list[MarketingVideo]) -> str:
        """Rota pilares: el siguiente al último usado."""
        pilares = pilares or list(DEFAULT_PILARES)
        if not recientes or recientes[0].pilar not in pilares:
            return pilares[0]
        return pilares[(pilares.index(recientes[0].pilar) + 1) % len(pilares)]

    async def generate_script(
        self, tema: str | None, pilar: str | None, user_email: str | None
    ) -> MarketingVideo:
        brand = await self.get_brand()
        recientes = await self.repo.list_videos(self.scope, limit=30)
        pilar = (pilar or "").strip() or self.pick_pilar(brand.pilares, recientes)
        usados = [
            f"{v.tema} — gancho: {self._gancho(v.guion)}" for v in recientes
        ]

        raw = await self.generator.generate_json(
            build_guion_prompt(brand, pilar, (tema or "").strip() or None, usados)
        )
        try:
            guion = GuionIA.model_validate(raw)
        except ValidationError as exc:
            raise MarketingGenerationError("El guion generado no tiene el formato esperado.") from exc
        guion.gancho_elegido = min(max(guion.gancho_elegido, 0), len(guion.ganchos) - 1)

        video = MarketingVideo(
            tenant_id=self.scope,
            fecha=datetime.now(ZoneInfo(BUSINESS_TIMEZONE)).strftime("%Y-%m-%d"),
            pilar=guion.pilar or pilar,
            tema=guion.tema,
            titulo=guion.titulo,
            guion=guion.model_dump(),
            created_by=user_email,
        )
        return await self.repo.save_video(video)

    async def generate_flow_package(self, video_id: str) -> MarketingVideo:
        video = await self.get_video(video_id)
        brand = await self.get_brand()
        raw = await self.generator.generate_json(build_flow_prompt(brand, video.guion))
        try:
            paquete = PaqueteFlowIA.model_validate(raw)
        except ValidationError as exc:
            raise MarketingGenerationError("El paquete Flow generado no tiene el formato esperado.") from exc

        # Se relee: durante la llamada a la IA pudo cambiar o borrarse.
        video = await self.get_video(video_id)
        video.paquete_flow = paquete.model_dump()
        # El video final era de los prompts anteriores: no debe publicarse por error.
        video.final_url = None
        video.final_generado_at = None
        if video.estado in ("GUION_LISTO", "PRODUCIDO"):
            video.estado = "FLOW_LISTO"
        video.updated_at = datetime.now(UTC)
        return await self.repo.save_video(video)

    async def set_estado(self, video_id: str, estado: str) -> MarketingVideo:
        video = await self.get_video(video_id)
        video.estado = estado
        video.updated_at = datetime.now(UTC)
        return await self.repo.save_video(video)

    async def delete_video(self, video_id: str) -> None:
        if not await self.repo.delete_video(video_id, self.scope):
            raise MarketingNotFoundError("Video no encontrado")

    @staticmethod
    def _gancho(guion: dict) -> str:
        ganchos = guion.get("ganchos") or []
        idx = guion.get("gancho_elegido", 0)
        return ganchos[idx] if isinstance(idx, int) and 0 <= idx < len(ganchos) else ""
