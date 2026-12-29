"""Contratos del Estudio de Marketing: persistencia y generador de contenido con IA."""
from abc import ABC, abstractmethod
from typing import Any

from app.domain.models.marketing import MarketingBrand, MarketingVideo


class MarketingRepository(ABC):
    """Acceso a datos del marketing de la plataforma (siempre con scope de plataforma)."""

    @abstractmethod
    async def get_brand(self, scope: str) -> MarketingBrand | None: ...

    @abstractmethod
    async def save_brand(self, brand: MarketingBrand) -> MarketingBrand: ...

    @abstractmethod
    async def list_videos(self, scope: str, limit: int = 50) -> list[MarketingVideo]: ...

    @abstractmethod
    async def get_video(self, video_id: str, scope: str) -> MarketingVideo | None: ...

    @abstractmethod
    async def save_video(self, video: MarketingVideo) -> MarketingVideo: ...

    @abstractmethod
    async def delete_video(self, video_id: str, scope: str) -> bool: ...


class MarketingContentGenerator(ABC):
    """Puerto hacia el modelo de IA que redacta guiones y prompts."""

    def missing_config(self) -> list[str]:
        """Variables de entorno que faltan para poder usarlo (vacío = listo)."""
        return []

    @abstractmethod
    async def generate_json(self, prompt: str) -> dict[str, Any]:
        """Devuelve la respuesta del modelo ya parseada como JSON."""


class MarketingNotConfiguredError(Exception):
    """Faltan claves en el servidor: se avisa antes de gastar cupo."""

    def __init__(self, faltan: list[str]):
        super().__init__(f"El Estudio de Marketing aún no está activado. Falta configurar: {', '.join(faltan)}.")


class MarketingGenerationError(Exception):
    """La IA no está configurada o devolvió algo inválido."""
