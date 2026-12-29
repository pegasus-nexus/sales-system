"""Contratos de la producción de video del Estudio de Marketing."""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, BinaryIO

from app.domain.models.marketing import MarketingClip, MarketingUsage


class ClipRepository(ABC):
    """Clips y registro de uso (siempre con scope de plataforma)."""

    @abstractmethod
    async def list_clips(self, video_id: str, scope: str) -> list[MarketingClip]: ...

    @abstractmethod
    async def get_clip(self, clip_id: str, video_id: str, scope: str) -> MarketingClip | None: ...

    @abstractmethod
    async def replace_clips(self, video_id: str, scope: str, clips: list[MarketingClip]) -> list[MarketingClip]: ...

    @abstractmethod
    async def claim_clip(
        self, clip_id: str, scope: str, from_states: tuple[str, ...], updates: dict[str, Any]
    ) -> bool:
        """Cambia el clip solo si sigue en uno de ``from_states`` (atómico). True si lo tomó."""

    @abstractmethod
    async def update_attempt(
        self, clip_id: str, scope: str, intento: int, from_states: tuple[str, ...], updates: dict[str, Any]
    ) -> bool:
        """Actualiza solo si el clip sigue en ese intento y en uno de ``from_states`` (atómico)."""

    @abstractmethod
    async def delete_clips(self, video_id: str, scope: str) -> None: ...

    @abstractmethod
    async def add_usage(self, usage: MarketingUsage) -> None: ...

    @abstractmethod
    async def usage_on(self, scope: str, fecha: str, tipo: str) -> int: ...

    @abstractmethod
    async def reserve_quota(self, scope: str, fecha: str, tipo: str, cantidad: int, limite: int) -> bool:
        """Reserva cupo del día de forma atómica. False si se pasaría del límite."""

    @abstractmethod
    async def release_quota(self, scope: str, fecha: str, tipo: str, cantidad: int) -> None: ...


class VideoClipGenerator(ABC):
    """Puerto hacia el modelo de IA que genera video."""

    model_name: str = ""

    def missing_config(self) -> list[str]:
        """Variables de entorno que faltan para poder usarlo (vacío = listo)."""
        return []

    @abstractmethod
    async def generate_clip(self, prompt: str) -> bytes:
        """Devuelve el MP4 generado."""


@dataclass
class StoredMedia:
    public_id: str
    url: str


class MediaStorage(ABC):
    """Puerto hacia el almacenamiento de video (CDN)."""

    def missing_config(self) -> list[str]:
        """Variables de entorno que faltan para poder usarlo (vacío = listo)."""
        return []

    @abstractmethod
    async def upload_video(self, data: bytes | BinaryIO, public_id: str) -> StoredMedia: ...

    @abstractmethod
    def build_concat_url(self, public_ids: list[str]) -> str: ...

    @abstractmethod
    async def delete_folder(self, folder: str) -> None: ...


class MarketingLimitError(Exception):
    """Se alcanzó el tope diario de generación (protege contra gasto descontrolado)."""


class MarketingConflictError(Exception):
    """La acción no aplica al estado actual del video o del clip."""
