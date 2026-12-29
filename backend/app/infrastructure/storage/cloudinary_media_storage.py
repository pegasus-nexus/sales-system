"""Almacenamiento de clips en Cloudinary y ensamblado del video final (splice)."""
import asyncio
import io
from typing import BinaryIO

import cloudinary
import cloudinary.api
import cloudinary.uploader
import cloudinary.utils

from app.core.config import settings
from app.domain.repositories.marketing_production_repository import MediaStorage, StoredMedia
from app.domain.repositories.marketing_repository import MarketingGenerationError

WIDTH, HEIGHT = 720, 1280
CHUNK_BYTES = 8 * 1024 * 1024  # Cloudinary exige partes de 5 MB o más


def _configure() -> None:
    if not (settings.CLOUDINARY_CLOUD_NAME and settings.CLOUDINARY_API_KEY and settings.CLOUDINARY_API_SECRET):
        raise MarketingGenerationError("Cloudinary no está configurado en el servidor.")
    cloudinary.config(
        cloud_name=settings.CLOUDINARY_CLOUD_NAME,
        api_key=settings.CLOUDINARY_API_KEY,
        api_secret=settings.CLOUDINARY_API_SECRET,
        secure=True,
    )


def concat_transformation(public_ids: list[str]) -> list[dict]:
    """Primer clip como base y los demás pegados al final, todos en 9:16."""
    fit = {"width": WIDTH, "height": HEIGHT, "crop": "fill"}
    steps: list[dict] = [dict(fit)]
    for pid in public_ids[1:]:
        steps.append({"overlay": f"video:{pid.replace('/', ':')}", "flags": "splice", **fit})
        steps.append({"flags": "layer_apply"})
    return steps


class CloudinaryMediaStorage(MediaStorage):
    def missing_config(self) -> list[str]:
        claves = ("CLOUDINARY_CLOUD_NAME", "CLOUDINARY_API_KEY", "CLOUDINARY_API_SECRET")
        return [c for c in claves if not getattr(settings, c)]

    async def upload_video(self, data: bytes | BinaryIO, public_id: str) -> StoredMedia:
        _configure()
        opciones: dict = {}
        if isinstance(data, bytes):
            source, subir = io.BytesIO(data), cloudinary.uploader.upload
        else:
            # upload() leería el archivo entero en memoria; upload_large() va por partes.
            source, subir = data, cloudinary.uploader.upload_large
            opciones["chunk_size"] = CHUNK_BYTES

        def _upload():
            return subir(
                source,
                resource_type="video",
                allowed_formats=["mp4", "mov", "webm"],
                public_id=public_id,
                overwrite=True,
                invalidate=True,
                **opciones,
            )

        try:
            res = await asyncio.to_thread(_upload)
        except Exception as exc:
            raise MarketingGenerationError("No se pudo guardar el video en Cloudinary.") from exc
        return StoredMedia(public_id=res["public_id"], url=res["secure_url"])

    def build_concat_url(self, public_ids: list[str]) -> str:
        if not public_ids:
            raise MarketingGenerationError("No hay clips listos para unir.")
        _configure()
        url, _ = cloudinary.utils.cloudinary_url(
            public_ids[0],
            resource_type="video",
            format="mp4",
            transformation=concat_transformation(public_ids),
        )
        return url

    async def delete_folder(self, folder: str) -> None:
        _configure()

        def _delete():
            cloudinary.api.delete_resources_by_prefix(f"{folder}/", resource_type="video", invalidate=True)

        await asyncio.to_thread(_delete)
