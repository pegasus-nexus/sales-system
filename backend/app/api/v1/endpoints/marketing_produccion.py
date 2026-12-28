"""Producción de video del Estudio de Marketing (solo administradores del SaaS)."""
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from starlette.datastructures import UploadFile

from app.application.services.marketing_production_service import (
    MarketingNotFound,
    MarketingProductionService,
)
from app.domain.models.marketing import MarketingClip, MarketingVideo
from app.domain.models.user import User, UserRole
from app.domain.repositories.marketing_production_repository import (
    MarketingConflictError,
    MarketingLimitError,
)
from app.domain.repositories.marketing_repository import MarketingGenerationError, MarketingNotConfiguredError
from app.domain.schemas.marketing import MongoId, OmitirClipRequest, RegenerarClipRequest
from app.infrastructure.ai.gemini_omni_video_generator import GeminiOmniVideoGenerator
from app.infrastructure.auth import require_roles
from app.infrastructure.core.rate_limit import limiter
from app.infrastructure.repositories.mongo_marketing_clip_repository import MongoMarketingClipRepository
from app.infrastructure.repositories.mongo_marketing_repository import MongoMarketingRepository
from app.infrastructure.storage.cloudinary_media_storage import CloudinaryMediaStorage

router = APIRouter(prefix="/marketing", tags=["marketing"])

SaasAdmin = Depends(require_roles([UserRole.SUPERADMIN, UserRole.SUPERADMIN_STAFF]))

MAX_UPLOAD_BYTES = 80 * 1024 * 1024
MARGEN_MULTIPART = 1024 * 1024  # envoltura del formulario
TIPOS_VIDEO = {"video/mp4", "video/quicktime", "video/webm"}


def get_production_service() -> MarketingProductionService:
    return MarketingProductionService(
        MongoMarketingRepository(),
        MongoMarketingClipRepository(),
        GeminiOmniVideoGenerator(),
        CloudinaryMediaStorage(),
    )


def clip_out(clip: MarketingClip) -> dict[str, Any]:
    data = clip.model_dump(exclude={"id", "revision_id", "tenant_id", "public_id"})
    data["id"] = str(clip.id)
    return data


def video_out(video: MarketingVideo) -> dict[str, Any]:
    data = video.model_dump(exclude={"id", "revision_id", "tenant_id"})
    data["id"] = str(video.id)
    return data


async def run(coro):
    try:
        return await coro
    except MarketingNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except MarketingConflictError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except MarketingLimitError as exc:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, str(exc)) from exc
    except MarketingNotConfiguredError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except MarketingGenerationError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc


def looks_like_video(head: bytes) -> bool:
    """MP4/MOV llevan 'ftyp' en el byte 4; WebM empieza con la firma EBML."""
    return head[4:8] == b"ftyp" or head[:4] == b"\x1a\x45\xdf\xa3"


def check_content_length(request: Request) -> None:
    """Corta peticiones grandes ANTES de leer el cuerpo."""
    raw = request.headers.get("content-length")
    if raw is None or not raw.isdigit():
        raise HTTPException(status.HTTP_411_LENGTH_REQUIRED, "Falta el tamaño del archivo.")
    if int(raw) > MAX_UPLOAD_BYTES + MARGEN_MULTIPART:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "El video supera los 80 MB.")


def limit_body(request: Request) -> Request:
    """Cuenta los bytes reales: con ``Transfer-Encoding: chunked`` el Content-Length puede mentir."""
    recibido = 0

    async def receive():
        nonlocal recibido
        message = await request.receive()
        recibido += len(message.get("body", b""))
        if recibido > MAX_UPLOAD_BYTES + MARGEN_MULTIPART:
            raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "El video supera los 80 MB.")
        return message

    return Request(request.scope, receive)


async def read_video_upload(request: Request) -> UploadFile:
    """Se llama tras la autenticación: el cuerpo no se parsea antes de validar el rol."""
    check_content_length(request)
    form = await limit_body(request).form(max_files=1, max_fields=1)
    archivo = form.get("archivo")
    if not isinstance(archivo, UploadFile):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Falta el archivo de video.")
    if archivo.content_type not in TIPOS_VIDEO:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Sube un video MP4, MOV o WebM.")
    head = await archivo.read(16)
    if not looks_like_video(head):
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "El archivo no parece un video válido.")
    await archivo.seek(0)
    return archivo


@router.get("/uso")
async def uso_hoy(_: User = SaasAdmin, svc: MarketingProductionService = Depends(get_production_service)):
    return await svc.usage_today()


@router.get("/videos/{video_id}/clips")
async def listar_clips(
    video_id: MongoId, _: User = SaasAdmin, svc: MarketingProductionService = Depends(get_production_service)
):
    return [clip_out(c) for c in await run(svc.list_clips(video_id))]


@router.post("/videos/{video_id}/produccion")
@limiter.limit("5/minute")
async def iniciar_produccion(
    request: Request,
    video_id: MongoId,
    user: User = SaasAdmin,
    svc: MarketingProductionService = Depends(get_production_service),
):
    clips = await run(svc.start_production(video_id, user.email or user.username))
    return [clip_out(c) for c in clips]


@router.post("/videos/{video_id}/clips/{clip_id}/generar")
@limiter.limit("10/minute")
async def regenerar_clip(
    request: Request,
    video_id: MongoId,
    clip_id: MongoId,
    body: RegenerarClipRequest,
    user: User = SaasAdmin,
    svc: MarketingProductionService = Depends(get_production_service),
):
    return clip_out(await run(svc.regenerate_clip(video_id, clip_id, body.prompt, user.email or user.username)))


@router.post("/videos/{video_id}/clips/{clip_id}/archivo")
@limiter.limit("10/minute")
async def subir_clip(
    request: Request,
    video_id: MongoId,
    clip_id: MongoId,
    _: User = SaasAdmin,
    svc: MarketingProductionService = Depends(get_production_service),
):
    archivo = await read_video_upload(request)
    try:
        # Se sube por partes desde el temporal en disco: no se carga el video entero en memoria.
        return clip_out(await run(svc.upload_clip(video_id, clip_id, archivo.file)))
    finally:
        await archivo.close()


@router.patch("/videos/{video_id}/clips/{clip_id}")
async def omitir_clip(
    video_id: MongoId,
    clip_id: MongoId,
    body: OmitirClipRequest,
    _: User = SaasAdmin,
    svc: MarketingProductionService = Depends(get_production_service),
):
    return clip_out(await run(svc.set_omitido(video_id, clip_id, body.omitido)))


@router.post("/videos/{video_id}/final")
@limiter.limit("10/minute")
async def ensamblar_final(
    request: Request,
    video_id: MongoId,
    _: User = SaasAdmin,
    svc: MarketingProductionService = Depends(get_production_service),
):
    return video_out(await run(svc.assemble_final(video_id)))
