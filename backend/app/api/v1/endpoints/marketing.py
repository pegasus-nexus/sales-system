"""Estudio de Marketing (solo administradores del SaaS)."""
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from app.application.services.marketing_service import (
    MarketingNotFoundError,
    MarketingService,
)
from app.domain.models.marketing import MarketingBrand, MarketingVideo
from app.domain.models.user import User, UserRole
from app.domain.repositories.marketing_repository import MarketingGenerationError
from app.domain.schemas.marketing import (
    CambiarEstadoRequest,
    GenerarGuionRequest,
    MarcaUpdate,
)
from app.infrastructure.ai.gemini_marketing_generator import GeminiMarketingGenerator
from app.infrastructure.auth import require_roles
from app.infrastructure.core.rate_limit import limiter
from app.infrastructure.repositories.mongo_marketing_repository import (
    MongoMarketingRepository,
)

router = APIRouter(prefix="/marketing", tags=["marketing"])

SaasAdmin = Depends(require_roles([UserRole.SUPERADMIN, UserRole.SUPERADMIN_STAFF]))


def get_marketing_service() -> MarketingService:
    return MarketingService(MongoMarketingRepository(), GeminiMarketingGenerator())


def _brand_out(brand: MarketingBrand) -> dict[str, Any]:
    return brand.model_dump(exclude={"id", "revision_id", "tenant_id"})


def _video_out(video: MarketingVideo) -> dict[str, Any]:
    data = video.model_dump(exclude={"id", "revision_id", "tenant_id"})
    data["id"] = str(video.id)
    return data


async def _run(coro):
    try:
        return await coro
    except MarketingNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except MarketingGenerationError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc


@router.get("/marca")
async def get_marca(_: User = SaasAdmin, svc: MarketingService = Depends(get_marketing_service)):
    return _brand_out(await svc.get_brand())


@router.put("/marca")
async def update_marca(
    body: MarcaUpdate,
    user: User = SaasAdmin,
    svc: MarketingService = Depends(get_marketing_service),
):
    return _brand_out(await svc.update_brand(body, user.email or user.username))


@router.get("/videos")
async def list_videos(
    limit: int = Query(50, ge=1, le=200),
    _: User = SaasAdmin,
    svc: MarketingService = Depends(get_marketing_service),
):
    return [_video_out(v) for v in await svc.list_videos(limit)]


@router.get("/videos/{video_id}")
async def get_video(video_id: str, _: User = SaasAdmin, svc: MarketingService = Depends(get_marketing_service)):
    return _video_out(await _run(svc.get_video(video_id)))


@router.post("/videos/guion", status_code=status.HTTP_201_CREATED)
@limiter.limit("10/minute")
async def generar_guion(
    request: Request,
    body: GenerarGuionRequest,
    user: User = SaasAdmin,
    svc: MarketingService = Depends(get_marketing_service),
):
    return _video_out(await _run(svc.generate_script(body.tema, body.pilar, user.email or user.username)))


@router.post("/videos/{video_id}/flow")
@limiter.limit("10/minute")
async def generar_paquete_flow(
    request: Request,
    video_id: str, _: User = SaasAdmin, svc: MarketingService = Depends(get_marketing_service)
):
    return _video_out(await _run(svc.generate_flow_package(video_id)))


@router.patch("/videos/{video_id}/estado")
async def cambiar_estado(
    video_id: str,
    body: CambiarEstadoRequest,
    _: User = SaasAdmin,
    svc: MarketingService = Depends(get_marketing_service),
):
    return _video_out(await _run(svc.set_estado(video_id, body.estado)))


@router.delete("/videos/{video_id}", status_code=status.HTTP_204_NO_CONTENT)
async def eliminar_video(
    video_id: str, _: User = SaasAdmin, svc: MarketingService = Depends(get_marketing_service)
):
    await _run(svc.delete_video(video_id))
