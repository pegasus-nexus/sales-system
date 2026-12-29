"""Modelos del Estudio de Marketing interno de Pegasus Nexus.

Es contenido de la plataforma (no de los clientes): todo se guarda con
``tenant_id = PLATFORM_SCOPE`` y solo lo usan los administradores del SaaS.
"""
from datetime import UTC, datetime
from typing import Any

from beanie import Document
from pydantic import Field
from pymongo import ASCENDING, DESCENDING, IndexModel

PLATFORM_SCOPE = "pegasus-platform"

ESTADOS_VIDEO = ("GUION_LISTO", "FLOW_LISTO", "PRODUCIDO", "PUBLICADO", "DESCARTADO")


def _now() -> datetime:
    return datetime.now(UTC)


class MarketingBrand(Document):
    tenant_id: str = PLATFORM_SCOPE
    nombre: str = "Pegasus Nexus"
    descripcion: str = ""
    mercado: str = ""
    sitio_web: str = ""
    redes: str = ""
    cta: str = ""
    publico: str = ""
    funciones: str = ""
    no_prometer: str = ""
    casos_reales: str = ""
    tono: str = ""
    estilo_visual: str = ""
    pilares: list[str] = Field(default_factory=list)
    updated_at: datetime = Field(default_factory=_now)
    updated_by: str | None = None

    class Settings:
        name = "marketing_brand"
        indexes = [IndexModel([("tenant_id", ASCENDING)], unique=True)]


class MarketingVideo(Document):
    tenant_id: str = PLATFORM_SCOPE
    fecha: str
    pilar: str
    tema: str
    titulo: str
    estado: str = "GUION_LISTO"
    guion: dict[str, Any]
    paquete_flow: dict[str, Any] | None = None
    final_url: str | None = None
    final_generado_at: datetime | None = None
    created_by: str | None = None
    created_at: datetime = Field(default_factory=_now)
    updated_at: datetime = Field(default_factory=_now)

    class Settings:
        name = "marketing_videos"
        indexes = [IndexModel([("tenant_id", ASCENDING), ("created_at", DESCENDING)])]


ESTADOS_CLIP = ("PENDIENTE", "GENERANDO", "LISTO", "ERROR", "OMITIDO")


class MarketingClip(Document):
    """Un segmento del video final: clip generado con IA o grabación de pantalla subida."""

    tenant_id: str = PLATFORM_SCOPE
    video_id: str
    orden: int
    escena: int
    tipo: str = "IA"  # IA | PANTALLA
    prompt: str = ""
    que_grabar: str = ""
    estado: str = "PENDIENTE"
    public_id: str | None = None
    url: str | None = None
    error: str | None = None
    intentos: int = 0
    started_at: datetime | None = None
    updated_at: datetime = Field(default_factory=_now)

    class Settings:
        name = "marketing_clips"
        indexes = [IndexModel([("tenant_id", ASCENDING), ("video_id", ASCENDING), ("orden", ASCENDING)])]


class MarketingUsage(Document):
    """Registro de cada generación de video con IA: sirve para topes de gasto y auditoría."""

    tenant_id: str = PLATFORM_SCOPE
    fecha: str  # día en la zona horaria del negocio (AAAA-MM-DD)
    tipo: str = "clip_video"
    cantidad: int = 1
    modelo: str = ""
    video_id: str | None = None
    clip_id: str | None = None
    usuario: str | None = None
    created_at: datetime = Field(default_factory=_now)

    class Settings:
        name = "marketing_usage"
        indexes = [IndexModel([("tenant_id", ASCENDING), ("fecha", ASCENDING), ("tipo", ASCENDING)])]
