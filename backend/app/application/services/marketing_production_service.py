"""Producción de video del Estudio de Marketing: del paquete de prompts al video final.

Flujo: línea de tiempo (un segmento por clip IA o grabación de pantalla) →
generación de cada clip IA en segundo plano → subida a Cloudinary →
ensamblado del video final. El estado vive en Mongo, así que la pantalla
solo consulta el progreso y nada se pierde si el navegador se cierra.
"""
import asyncio
import logging
from collections.abc import Awaitable, Callable, Coroutine
from datetime import UTC, datetime, timedelta
from typing import Any, BinaryIO, TypeVar
from weakref import WeakValueDictionary
from zoneinfo import ZoneInfo

from app.core.config import BUSINESS_TIMEZONE, settings
from app.domain.models.marketing import PLATFORM_SCOPE, MarketingClip, MarketingUsage, MarketingVideo
from app.domain.repositories.marketing_production_repository import (
    ClipRepository,
    MarketingConflictError,
    MarketingLimitError,
    MediaStorage,
    VideoClipGenerator,
)
from app.domain.repositories.marketing_repository import (
    MarketingGenerationError,
    MarketingNotConfiguredError,
    MarketingRepository,
)

logger = logging.getLogger(__name__)
T = TypeVar("T")

MAX_SEGMENTOS = 20
STALE_AFTER = timedelta(minutes=15)  # el generador corta a los 10 min
USO_CLIP = "clip_video"
FOLDER = "pegasus-marketing"

# Pocas generaciones a la vez: protege la cuota y la memoria del servidor.
_SLOTS = asyncio.Semaphore(2)
_TASKS: set[asyncio.Task] = set()
# Un candado por video (el servicio se crea en cada petición). Vale para un solo proceso.
_LOCKS: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()


def _video_lock(video_id: str) -> asyncio.Lock:
    lock = _LOCKS.get(video_id)
    if lock is None:
        lock = _LOCKS[video_id] = asyncio.Lock()
    return lock


def _spawn(coro: Coroutine) -> None:
    task = asyncio.create_task(coro)
    _TASKS.add(task)
    task.add_done_callback(_TASKS.discard)


def _public_id(video_id: str, clip_id: str, intento: int) -> str:
    """Un archivo por intento: una subida vieja no reemplaza a la nueva ni deja caché desactualizada."""
    return f"{FOLDER}/{video_id}/{clip_id}-{intento}"


class MarketingNotFound(Exception):
    pass


def build_timeline(video: MarketingVideo) -> list[MarketingClip]:
    """Convierte el paquete de prompts en segmentos ordenados por escena."""
    paquete = video.paquete_flow or {}
    estilo = (paquete.get("bloque_estilo") or "").strip()
    personajes = "\n".join(
        f"{p.get('id', '')}: {p.get('descripcion', '')}" for p in paquete.get("personajes") or []
    )
    contexto = "\n\n".join(x for x in (estilo, f"Characters:\n{personajes}" if personajes else "") if x)

    filas: list[tuple[tuple[int, int, int], MarketingClip]] = []
    for c in paquete.get("clips") or []:
        prompt = f"{contexto}\n\n{c.get('prompt', '')}".strip()
        clip = MarketingClip(video_id=str(video.id), orden=0, escena=int(c.get("escena") or 0), tipo="IA", prompt=prompt)
        filas.append(((clip.escena, 0, int(c.get("n") or 0)), clip))
    for i, g in enumerate(paquete.get("grabaciones") or []):
        clip = MarketingClip(
            video_id=str(video.id), orden=0, escena=int(g.get("escena") or 0), tipo="PANTALLA",
            que_grabar=f"{g.get('que_grabar', '')} ({g.get('duracion', '')})".strip(" ()"),
        )
        filas.append(((clip.escena, 1, i), clip))

    filas.sort(key=lambda f: f[0])
    clips = [c for _, c in filas][:MAX_SEGMENTOS]
    for i, clip in enumerate(clips):
        clip.orden = i + 1
        clip.tenant_id = PLATFORM_SCOPE
    return clips


class MarketingProductionService:
    def __init__(
        self,
        videos: MarketingRepository,
        clips: ClipRepository,
        generator: VideoClipGenerator,
        storage: MediaStorage,
        spawn: Callable[[Coroutine], None] = _spawn,
    ):
        self.videos = videos
        self.clips = clips
        self.generator = generator
        self.storage = storage
        self.spawn = spawn
        self.scope = PLATFORM_SCOPE

    # ---- Consultas ----
    async def _video(self, video_id: str) -> MarketingVideo:
        video = await self.videos.get_video(video_id, self.scope)
        if video is None:
            raise MarketingNotFound("Video no encontrado")
        return video

    async def _clip(self, video_id: str, clip_id: str) -> MarketingClip:
        clip = await self.clips.get_clip(clip_id, video_id, self.scope)
        if clip is None:
            raise MarketingNotFound("Clip no encontrado")
        return clip

    async def list_clips(self, video_id: str) -> list[MarketingClip]:
        await self._video(video_id)
        clips = await self.clips.list_clips(video_id, self.scope)
        ahora = datetime.now(UTC)
        hay_anterior_activo = False
        for clip in clips:
            if clip.estado != "GENERANDO":
                continue
            started = clip.started_at.replace(tzinfo=UTC) if clip.started_at and clip.started_at.tzinfo is None else clip.started_at
            # Con uno anterior activo puede seguir en cola: todavía no se da por perdido.
            if not started or ahora - started <= STALE_AFTER or hay_anterior_activo:
                hay_anterior_activo = True
                continue
            cambios = {"estado": "ERROR", "error": "La generación se interrumpió. Vuelve a intentarlo."}
            if await self.clips.update_attempt(str(clip.id), self.scope, clip.intentos, ("GENERANDO",), cambios):
                clip.estado, clip.error = cambios["estado"], cambios["error"]
        return clips

    @staticmethod
    def _hoy() -> str:
        return datetime.now(ZoneInfo(BUSINESS_TIMEZONE)).strftime("%Y-%m-%d")

    async def usage_today(self) -> dict[str, Any]:
        usados = await self.clips.usage_on(self.scope, self._hoy(), USO_CLIP)
        limite = settings.MARKETING_MAX_CLIPS_PER_DAY
        return {
            "fecha": self._hoy(),
            "clips_generados": usados,
            "limite_diario": limite,
            "disponibles": max(limite - usados, 0),
            "costo_estimado_usd": round(usados * settings.MARKETING_CLIP_COST_USD, 2),
            "costo_por_clip_usd": settings.MARKETING_CLIP_COST_USD,
            "modelo": self.generator.model_name,
            "faltan_ia": self.generator.missing_config(),
            "faltan_almacenamiento": self.storage.missing_config(),
        }

    def _exigir_claves(self, *puertos: VideoClipGenerator | MediaStorage) -> None:
        if faltan := [clave for p in puertos for clave in p.missing_config()]:
            raise MarketingNotConfiguredError(faltan)

    async def _reserve(self, cantidad: int) -> str:
        """Reserva cupo atómicamente ANTES de gastar. Devuelve el día reservado."""
        fecha, limite = self._hoy(), settings.MARKETING_MAX_CLIPS_PER_DAY
        if not await self.clips.reserve_quota(self.scope, fecha, USO_CLIP, cantidad, limite):
            usados = await self.clips.usage_on(self.scope, fecha, USO_CLIP)
            raise MarketingLimitError(
                f"Tope diario: {usados}/{limite} clips hoy; no alcanza para {cantidad} más. "
                "Sube MARKETING_MAX_CLIPS_PER_DAY si necesitas más."
            )
        return fecha

    # ---- Línea de tiempo ----
    async def reset_timeline(self, video_id: str) -> None:
        """Borra los clips (p. ej. al regenerar los prompts). No si hay uno generándose."""
        await self._exigir_sin_generaciones(video_id)
        await self.clips.delete_clips(video_id, self.scope)

    async def _exigir_sin_generaciones(self, video_id: str) -> None:
        actuales = await self.clips.list_clips(video_id, self.scope)
        if any(c.estado == "GENERANDO" for c in actuales):
            raise MarketingConflictError("Hay clips generándose; espera a que terminen.")

    async def renew_prompts(self, video_id: str, generar: Callable[[], Awaitable[T]]) -> T:
        """Genera prompts nuevos y solo si sale bien descarta los clips viejos."""
        async with _video_lock(video_id):
            await self._exigir_sin_generaciones(video_id)
            resultado = await generar()
            await self.clips.delete_clips(video_id, self.scope)
            return resultado

    async def delete_video(self, video_id: str, borrar: Callable[[], Awaitable[None]]) -> None:
        """Borra el video y sus clips; con el candado nadie inicia una producción a la vez."""
        async with _video_lock(video_id):
            await self._exigir_sin_generaciones(video_id)
            await borrar()
            await self.delete_media(video_id)

    async def start_production(self, video_id: str, user: str | None) -> list[MarketingClip]:
        # Con el candado, un doble envío no crea dos líneas de tiempo ni paga dos veces.
        async with _video_lock(video_id):
            return await self._start_production(video_id, user)

    async def _start_production(self, video_id: str, user: str | None) -> list[MarketingClip]:
        video = await self._video(video_id)
        if not video.paquete_flow:
            raise MarketingConflictError("Primero genera los prompts del video.")
        self._exigir_claves(self.generator, self.storage)
        clips = await self.clips.list_clips(video_id, self.scope)
        if not clips:
            clips = await self.clips.replace_clips(video_id, self.scope, build_timeline(video))
        if not clips:
            raise MarketingConflictError("El paquete no tiene clips para generar.")

        pendientes = [c for c in clips if c.tipo == "IA" and c.estado in ("PENDIENTE", "ERROR")]
        if pendientes:
            fecha = await self._reserve(len(pendientes))
            for clip in pendientes:
                try:
                    await self._launch(clip, video_id, clip.prompt, user, ("PENDIENTE", "ERROR"), fecha)
                except MarketingConflictError:
                    await self.clips.release_quota(self.scope, fecha, USO_CLIP, 1)  # otro ya lo lanzó
        return await self.clips.list_clips(video_id, self.scope)

    async def regenerate_clip(self, video_id: str, clip_id: str, prompt: str | None, user: str | None) -> MarketingClip:
        async with _video_lock(video_id):
            return await self._regenerate_clip(video_id, clip_id, prompt, user)

    async def _regenerate_clip(self, video_id: str, clip_id: str, prompt: str | None, user: str | None) -> MarketingClip:
        await self._video(video_id)
        clip = await self._clip(video_id, clip_id)
        if clip.tipo != "IA":
            raise MarketingConflictError("Las grabaciones de pantalla se suben, no se generan.")
        self._exigir_claves(self.generator, self.storage)
        prompt = (prompt or "").strip() or clip.prompt
        fecha = await self._reserve(1)
        try:
            await self._launch(clip, video_id, prompt, user, ("PENDIENTE", "ERROR", "LISTO"), fecha)
        except MarketingConflictError:
            await self.clips.release_quota(self.scope, fecha, USO_CLIP, 1)
            raise
        return await self._clip(video_id, clip_id)

    async def _launch(
        self, clip: MarketingClip, video_id: str, prompt: str, user: str | None, desde: tuple[str, ...], fecha: str
    ) -> None:
        clip_id = str(clip.id)
        intento = await self._claim(
            video_id, clip_id, desde, {"prompt": prompt, "error": None}, "Ese clip ya se está generando."
        )
        await self.clips.add_usage(MarketingUsage(
            tenant_id=self.scope, fecha=fecha, tipo=USO_CLIP, modelo=self.generator.model_name,
            video_id=video_id, clip_id=clip_id, usuario=user,
        ))
        self.spawn(self._run_clip(video_id, clip_id, prompt, intento, fecha))

    async def _claim(
        self, video_id: str, clip_id: str, desde: tuple[str, ...], cambios: dict[str, Any], ocupado: str
    ) -> int:
        """Toma el clip en exclusiva y devuelve su número de intento."""
        cambios = {**cambios, "estado": "GENERANDO", "started_at": datetime.now(UTC)}
        if not await self.clips.claim_clip(clip_id, self.scope, desde, cambios):
            raise MarketingConflictError(ocupado)
        return (await self._clip(video_id, clip_id)).intentos

    async def _run_clip(self, video_id: str, clip_id: str, prompt: str, intento: int, fecha: str) -> None:
        # Todo cambio exige el mismo intento: una tarea vieja no pisa un reintento ni una subida.
        async def guardar(cambios: dict[str, Any], desde: tuple[str, ...] = ("GENERANDO", "ERROR")) -> bool:
            return await self.clips.update_attempt(clip_id, self.scope, intento, desde, cambios)

        try:
            async with _SLOTS:
                # El plazo cuenta desde que le toca el turno, no desde que entró en cola.
                if not await guardar({"estado": "GENERANDO", "error": None, "started_at": datetime.now(UTC)}):
                    await self.clips.release_quota(self.scope, fecha, USO_CLIP, 1)  # reemplazado o borrado: sin gasto
                    return
                data = await self.generator.generate_clip(prompt)
                clip = await self.clips.get_clip(clip_id, video_id, self.scope)
                if clip is None or clip.intentos != intento:
                    return  # borrado o reemplazado mientras se generaba: no subir el archivo
                media = await self.storage.upload_video(data, _public_id(video_id, clip_id, intento))
            await guardar({"estado": "LISTO", "url": media.url, "public_id": media.public_id, "error": None})
        except MarketingGenerationError as exc:
            await guardar({"estado": "ERROR", "error": str(exc)}, ("GENERANDO",))
        except Exception:
            logger.exception("Fallo inesperado generando el clip %s", clip_id)
            await guardar({"estado": "ERROR", "error": "Error inesperado al generar."}, ("GENERANDO",))

    # ---- Edición manual ----
    async def upload_clip(self, video_id: str, clip_id: str, data: bytes | BinaryIO) -> MarketingClip:
        # Se reserva el clip durante la subida para que nadie lo genere ni borre el video a la vez.
        async with _video_lock(video_id):
            await self._video(video_id)
            clip = await self._clip(video_id, clip_id)
            if clip.estado == "GENERANDO":
                raise MarketingConflictError("Ese clip se está generando.")
            self._exigir_claves(self.storage)
            previo = clip.estado
            intento = await self._claim(
                video_id, clip_id, (previo,), {}, "Ese clip está ocupado; vuelve a intentarlo."
            )
        try:
            media = await self.storage.upload_video(data, _public_id(video_id, clip_id, intento))
        except BaseException:  # incluye la cancelación si el navegador corta la subida
            await self.clips.update_attempt(clip_id, self.scope, intento, ("GENERANDO", "ERROR"), {"estado": previo})
            raise
        await self.clips.update_attempt(clip_id, self.scope, intento, ("GENERANDO", "ERROR"), {
            "estado": "LISTO", "url": media.url, "public_id": media.public_id, "error": None,
        })
        return await self._clip(video_id, clip_id)

    async def set_omitido(self, video_id: str, clip_id: str, omitido: bool) -> MarketingClip:
        async with _video_lock(video_id):
            return await self._set_omitido(video_id, clip_id, omitido)

    async def _set_omitido(self, video_id: str, clip_id: str, omitido: bool) -> MarketingClip:
        await self._video(video_id)
        clip = await self._clip(video_id, clip_id)
        if clip.estado == "GENERANDO":
            raise MarketingConflictError("Ese clip se está generando.")
        estado = "OMITIDO" if omitido else ("LISTO" if clip.url else "PENDIENTE")
        if not await self.clips.update_attempt(clip_id, self.scope, clip.intentos, (clip.estado,), {"estado": estado}):
            raise MarketingConflictError("El clip cambió mientras tanto; vuelve a intentarlo.")
        return await self._clip(video_id, clip_id)

    # ---- Video final ----
    async def assemble_final(self, video_id: str) -> MarketingVideo:
        async with _video_lock(video_id):
            return await self._assemble_final(video_id)

    async def _assemble_final(self, video_id: str) -> MarketingVideo:
        video = await self._video(video_id)
        clips = [c for c in await self.list_clips(video_id) if c.estado != "OMITIDO"]
        faltan = [c.orden for c in clips if c.estado != "LISTO" or not c.public_id]
        if not clips:
            raise MarketingConflictError("No hay clips para unir.")
        if faltan:
            raise MarketingConflictError(
                f"Faltan segmentos: {', '.join(map(str, faltan))}. Genéralos, súbelos u omítelos."
            )
        self._exigir_claves(self.storage)
        video.final_url = self.storage.build_concat_url([c.public_id for c in clips if c.public_id])
        video.final_generado_at = datetime.now(UTC)
        if video.estado in ("GUION_LISTO", "FLOW_LISTO"):
            video.estado = "PRODUCIDO"
        video.updated_at = datetime.now(UTC)
        return await self.videos.save_video(video)

    async def delete_media(self, video_id: str) -> None:
        """Limpieza al borrar un video: clips y archivos (los archivos, sin bloquear)."""
        await self.clips.delete_clips(video_id, self.scope)
        try:
            await self.storage.delete_folder(f"{FOLDER}/{video_id}")
        except Exception:
            logger.warning("No se pudieron borrar los archivos de %s en Cloudinary", video_id)
