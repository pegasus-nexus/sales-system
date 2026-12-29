"""Esquemas del Estudio de Marketing (entrada de API y salida validada de la IA)."""
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field, StringConstraints


# ---- Salida de la IA: guion ----
class EscenaGuion(BaseModel):
    n: int
    tiempo: str
    visual: str
    locucion: str = ""
    texto_pantalla: str = ""
    tipo: Literal["IA", "PANTALLA", "LOGO"] = "IA"


class CopyPublicacion(BaseModel):
    descripcion: str = ""
    hashtags: list[str] = Field(default_factory=list)


class GuionIA(BaseModel):
    titulo: str
    pilar: str
    tema: str
    duracion_segundos: int = 40
    ganchos: list[str] = Field(min_length=1)
    gancho_elegido: int = 0
    escenas: list[EscenaGuion] = Field(min_length=1)
    locucion_completa: str = ""
    publicacion: CopyPublicacion = Field(default_factory=CopyPublicacion)
    verificar: list[str] = Field(default_factory=list)


# ---- Salida de la IA: paquete para Google Flow ----
class PersonajeFlow(BaseModel):
    id: str
    descripcion: str


class ClipFlow(BaseModel):
    n: int
    escena: int
    tiempo: str = ""
    prompt: str
    variante_b: str = ""


class GrabacionPantalla(BaseModel):
    escena: int
    que_grabar: str
    duracion: str = ""


class EdicionFlow(BaseModel):
    orden: list[str] = Field(default_factory=list)
    subtitulos: list[str] = Field(default_factory=list)
    musica: str = ""
    cierre: str = ""


class PaqueteFlowIA(BaseModel):
    bloque_estilo: str
    personajes: list[PersonajeFlow] = Field(default_factory=list)
    clips: list[ClipFlow] = Field(default_factory=list)
    grabaciones: list[GrabacionPantalla] = Field(default_factory=list)
    edicion: EdicionFlow = Field(default_factory=EdicionFlow)
    riesgos: list[str] = Field(default_factory=list)


# ---- Entrada de la API ----
class GenerarGuionRequest(BaseModel):
    tema: str | None = Field(default=None, max_length=300)
    pilar: str | None = Field(default=None, max_length=120)


class CambiarEstadoRequest(BaseModel):
    estado: Literal["GUION_LISTO", "FLOW_LISTO", "PRODUCIDO", "PUBLICADO", "DESCARTADO"]


class MarcaUpdate(BaseModel):
    nombre: str = Field(max_length=120)
    descripcion: str = Field(default="", max_length=3000)
    mercado: str = Field(default="", max_length=300)
    sitio_web: str = Field(default="", max_length=300)
    redes: str = Field(default="", max_length=1000)
    cta: str = Field(default="", max_length=500)
    publico: str = Field(default="", max_length=3000)
    funciones: str = Field(default="", max_length=5000)
    no_prometer: str = Field(default="", max_length=2000)
    casos_reales: str = Field(default="", max_length=2000)
    tono: str = Field(default="", max_length=2000)
    estilo_visual: str = Field(default="", max_length=2000)
    pilares: list[Annotated[str, StringConstraints(max_length=120)]] = Field(default_factory=list, max_length=12)


# Mongo acepta el id en mayúsculas, pero clips, candados y carpetas usan el texto en minúsculas.
MongoId = Annotated[str, AfterValidator(str.lower)]


class RegenerarClipRequest(BaseModel):
    prompt: str | None = Field(default=None, max_length=6000)


class OmitirClipRequest(BaseModel):
    omitido: bool
