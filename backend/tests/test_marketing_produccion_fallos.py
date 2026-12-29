"""Producción de video: fallos, clips atascados y concurrencia (fakes en memoria).

No requiere MongoDB, GEMINI_API_KEY ni Cloudinary.
"""
import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from beanie import PydanticObjectId

from app.application.services.marketing_production_service import (
    STALE_AFTER,
    MarketingNotFound,
    MarketingProductionService,
)
from app.core.config import settings
from app.domain.models.marketing import PLATFORM_SCOPE
from app.domain.repositories.marketing_production_repository import (
    MarketingConflictError,
)
from app.domain.repositories.marketing_repository import MarketingGenerationError
from tests.test_marketing_produccion import (  # noqa: F401  (beanie_sin_red es autouse)
    FakeClips,
    FakeGenerator,
    FakeStorage,
    FakeVideos,
    _drain,
    _service,
    _video,
    beanie_sin_red,
)

USO = "clip_video"


class ClipsConLatencia(FakeClips):
    """Cede el control al leer, como una consulta real a Mongo."""

    async def list_clips(self, video_id, scope):
        foto = await super().list_clips(video_id, scope)
        await asyncio.sleep(0)
        return foto

    async def replace_clips(self, video_id, scope, clips):
        # El repositorio real borra e inserta en dos operaciones separadas.
        await self.delete_clips(video_id, scope)
        await asyncio.sleep(0)
        for c in clips:
            c.id = PydanticObjectId()
            self.clips[str(c.id)] = c
        return await self.list_clips(video_id, scope)


class StorageRoto(FakeStorage):
    async def upload_video(self, data, public_id):
        raise MarketingGenerationError("No se pudo guardar el video en Cloudinary.")


class GeneradorQueRevienta(FakeGenerator):
    async def generate_clip(self, prompt):
        raise RuntimeError("detalle interno secreto")


def _con(video, clips=None, storage=None, gen=None):
    spawned: list = []
    svc = MarketingProductionService(
        FakeVideos(video), clips or FakeClips(), gen or FakeGenerator(),
        storage or FakeStorage(), spawn=spawned.append,
    )
    return svc, spawned


async def _uso(svc):
    return await svc.clips.usage_on(PLATFORM_SCOPE, svc._hoy(), USO)


async def test_fallo_al_subir_a_cloudinary_tras_generar_deja_el_clip_en_error():
    video = _video()
    svc, spawned = _con(video, storage=StorageRoto())
    await svc.start_production(str(video.id), None)
    await _drain(spawned)
    ia = [c for c in await svc.list_clips(str(video.id)) if c.tipo == "IA"]
    assert all(c.estado == "ERROR" and "Cloudinary" in c.error and c.url is None for c in ia)
    assert await _uso(svc) == 2  # Gemini ya cobró: el cupo no se devuelve


async def test_fallo_al_subir_manualmente_no_cambia_el_clip():
    video = _video()
    svc, spawned = _con(video, storage=StorageRoto())
    clips = await svc.start_production(str(video.id), None)
    pantalla = next(c for c in clips if c.tipo == "PANTALLA")
    with pytest.raises(MarketingGenerationError):
        await svc.upload_clip(str(video.id), str(pantalla.id), b"x")
    assert pantalla.estado == "PENDIENTE" and pantalla.url is None
    for coro in spawned:
        coro.close()


async def test_excepcion_inesperada_no_deja_el_clip_colgado_ni_filtra_detalles():
    video = _video()
    svc, spawned = _con(video, gen=GeneradorQueRevienta())
    await svc.start_production(str(video.id), None)
    await _drain(spawned)
    ia = [c for c in await svc.list_clips(str(video.id)) if c.tipo == "IA"]
    assert all(c.estado == "ERROR" and "secreto" not in c.error for c in ia)


async def test_started_at_sin_zona_horaria_tambien_vence():
    """Mongo devuelve fechas naive (UTC)."""
    video = _video()
    svc, spawned = _service(video)
    clips = await svc.start_production(str(video.id), None)
    viejo = datetime.now(UTC) - STALE_AFTER - timedelta(minutes=1)
    clips[0].started_at = viejo.replace(tzinfo=None)
    clips = await svc.list_clips(str(video.id))
    assert [clips[0].estado, clips[2].estado] == ["ERROR", "GENERANDO"]
    for coro in spawned:
        coro.close()


async def test_regenerar_sin_cupo_no_toca_el_clip(monkeypatch):
    monkeypatch.setattr(settings, "MARKETING_MAX_CLIPS_PER_DAY", 2)
    video = _video()
    svc, spawned = _service(video)
    clips = await svc.start_production(str(video.id), None)
    await _drain(spawned)
    with pytest.raises(Exception, match="Tope diario: 2/2"):
        await svc.regenerate_clip(str(video.id), str(clips[0].id), "otro", None)
    assert clips[0].estado == "LISTO" and spawned == []


async def test_no_se_opera_un_clip_a_traves_de_otro_video():
    video = _video()
    svc, spawned = _service(video)
    clips = await svc.start_production(str(video.id), None)
    await _drain(spawned)
    otro = _video()
    svc.videos.video = otro
    for accion in (
        svc.regenerate_clip(str(otro.id), str(clips[0].id), None, None),
        svc.upload_clip(str(otro.id), str(clips[0].id), b"x"),
        svc.set_omitido(str(otro.id), str(clips[0].id), True),
    ):
        with pytest.raises(MarketingNotFound):
            await accion


async def test_doble_envio_con_linea_de_tiempo_existente_lanza_una_vez():
    video = _video()
    svc, spawned = _con(video, clips=ClipsConLatencia(), gen=FakeGenerator(fail=True))
    await svc.start_production(str(video.id), None)
    await _drain(spawned)  # quedan en ERROR, listos para reintentar
    await asyncio.gather(*(svc.start_production(str(video.id), None) for _ in range(2)))
    assert len(spawned) == 2
    assert await _uso(svc) == 4  # 2 iniciales + 2 reintentos
    await _drain(spawned)


# ---- Concurrencia, cola y reintentos ----
async def test_doble_envio_inicial_concurrente_no_duplica_el_gasto():
    video = _video()
    svc, spawned = _con(video, clips=ClipsConLatencia())
    await asyncio.gather(
        *(svc.start_production(str(video.id), None) for _ in range(2)), return_exceptions=True
    )
    lanzados, usados = len(spawned), await _uso(svc)
    await _drain(spawned)
    assert (lanzados, usados) == (2, 2)


async def test_clip_en_cola_no_se_marca_como_interrumpido():
    """El semáforo admite 2 a la vez: los demás esperan turno con started_at ya fijado."""
    video = _video()
    svc, spawned = _service(video)
    clips = await svc.start_production(str(video.id), None)
    clips[2].started_at = datetime.now(UTC) - timedelta(minutes=16)  # su tarea sigue pendiente
    clips = await svc.list_clips(str(video.id))
    estado = clips[2].estado
    for coro in spawned:
        coro.close()
    assert estado == "GENERANDO"


async def test_tarea_vieja_no_pisa_el_resultado_del_reintento():
    video = _video()
    svc, spawned = _service(video)
    clips = await svc.start_production(str(video.id), None)
    tarea_vieja = spawned.pop(0)
    spawned.pop().close()
    clips[0].started_at = datetime.now(UTC) - timedelta(minutes=16)
    await svc.list_clips(str(video.id))  # la da por interrumpida
    await svc.regenerate_clip(str(video.id), str(clips[0].id), "v2", None)
    await _drain(spawned)  # el reintento termina bien
    svc.generator.fail = True
    await tarea_vieja  # la tarea original falla tarde
    assert clips[0].estado == "LISTO"


async def test_no_se_puede_generar_mientras_se_sube_el_mismo_clip():
    class StorageLento(FakeStorage):
        def __init__(self):
            super().__init__()
            self.entro, self.seguir = asyncio.Event(), asyncio.Event()

        async def upload_video(self, data, public_id):
            self.entro.set()
            await self.seguir.wait()
            return await super().upload_video(data, public_id)

    video = _video()
    storage = StorageLento()
    svc, spawned = _con(video, storage=storage, gen=FakeGenerator(fail=True))
    clips = await svc.start_production(str(video.id), None)
    await _drain(spawned)
    subida = asyncio.create_task(svc.upload_clip(str(video.id), str(clips[0].id), b"x"))
    await storage.entro.wait()
    try:
        with pytest.raises(MarketingConflictError):
            await svc.regenerate_clip(str(video.id), str(clips[0].id), None, None)
    finally:
        storage.seguir.set()
        await subida
        for coro in spawned:
            coro.close()


async def test_intento_reemplazado_en_cola_no_genera_y_devuelve_el_cupo():
    video = _video()
    svc, spawned = _service(video)
    clips = await svc.start_production(str(video.id), None)
    vieja = spawned.pop(0)
    clips[0].started_at = datetime.now(UTC) - timedelta(minutes=16)
    await svc.list_clips(str(video.id))
    await svc.regenerate_clip(str(video.id), str(clips[0].id), "v2", None)
    assert await _uso(svc) == 3
    await vieja
    assert svc.generator.prompts == [] and await _uso(svc) == 2
    await _drain(spawned)
    assert clips[0].estado == "LISTO" and svc.generator.prompts[-1] == "v2"


async def test_clip_dado_por_perdido_se_recupera_si_su_tarea_termina():
    video = _video()
    svc, spawned = _service(video)
    clips = await svc.start_production(str(video.id), None)
    clips[0].started_at = datetime.now(UTC) - timedelta(minutes=16)
    assert (await svc.list_clips(str(video.id)))[0].estado == "ERROR"
    await _drain(spawned)
    assert clips[0].estado == "LISTO" and clips[0].error is None


async def test_tras_un_reinicio_vence_toda_la_cola():
    video = _video()
    svc, spawned = _service(video)
    clips = await svc.start_production(str(video.id), None)
    for c in (clips[0], clips[2]):
        c.started_at = datetime.now(UTC) - timedelta(minutes=16)
    clips = await svc.list_clips(str(video.id))
    assert [clips[0].estado, clips[2].estado] == ["ERROR", "ERROR"]
    for coro in spawned:
        coro.close()


async def test_subida_fallida_restaura_un_clip_listo():
    video = _video()
    svc, spawned = _service(video)
    clips = await svc.start_production(str(video.id), None)
    await _drain(spawned)
    url = clips[0].url
    svc.storage = StorageRoto()
    with pytest.raises(MarketingGenerationError):
        await svc.upload_clip(str(video.id), str(clips[0].id), b"x")
    assert clips[0].estado == "LISTO" and clips[0].url == url


async def test_prompts_nuevos_descartan_los_clips_viejos_solo_si_salen_bien():
    video = _video()
    svc, spawned = _service(video)
    await svc.start_production(str(video.id), None)

    async def generar():
        return "paquete"

    with pytest.raises(MarketingConflictError):
        await svc.renew_prompts(str(video.id), generar)
    await _drain(spawned)
    assert await svc.renew_prompts(str(video.id), generar) == "paquete"
    assert await svc.clips.list_clips(str(video.id), PLATFORM_SCOPE) == []
