from datetime import UTC, datetime
from typing import Any

from beanie import PydanticObjectId
from pymongo.errors import DuplicateKeyError

from app.domain.models.marketing import MarketingClip, MarketingUsage
from app.domain.repositories.marketing_production_repository import ClipRepository


def _oid(value: str) -> PydanticObjectId | None:
    try:
        return PydanticObjectId(value)
    except Exception:
        return None


class MongoMarketingClipRepository(ClipRepository):
    async def list_clips(self, video_id: str, scope: str) -> list[MarketingClip]:
        return (
            await MarketingClip.find(MarketingClip.tenant_id == scope, MarketingClip.video_id == video_id)
            .sort(+MarketingClip.orden)
            .to_list()
        )

    async def get_clip(self, clip_id: str, video_id: str, scope: str) -> MarketingClip | None:
        oid = _oid(clip_id)
        if oid is None:
            return None
        return await MarketingClip.find_one(
            MarketingClip.id == oid,
            MarketingClip.tenant_id == scope,
            MarketingClip.video_id == video_id,
        )

    async def replace_clips(self, video_id: str, scope: str, clips: list[MarketingClip]) -> list[MarketingClip]:
        await self.delete_clips(video_id, scope)
        if clips:
            await MarketingClip.insert_many(clips)
        return await self.list_clips(video_id, scope)

    async def claim_clip(
        self, clip_id: str, scope: str, from_states: tuple[str, ...], updates: dict[str, Any]
    ) -> bool:
        oid = _oid(clip_id)
        if oid is None:
            return False
        result = await MarketingClip.get_pymongo_collection().update_one(
            {"_id": oid, "tenant_id": scope, "estado": {"$in": list(from_states)}},
            {"$set": {**updates, "updated_at": datetime.now(UTC)}, "$inc": {"intentos": 1}},
        )
        return result.modified_count == 1

    async def update_attempt(
        self, clip_id: str, scope: str, intento: int, from_states: tuple[str, ...], updates: dict[str, Any]
    ) -> bool:
        oid = _oid(clip_id)
        if oid is None:
            return False
        result = await MarketingClip.get_pymongo_collection().update_one(
            {"_id": oid, "tenant_id": scope, "intentos": intento, "estado": {"$in": list(from_states)}},
            {"$set": {**updates, "updated_at": datetime.now(UTC)}},
        )
        return result.matched_count == 1

    async def delete_clips(self, video_id: str, scope: str) -> None:
        await MarketingClip.find(
            MarketingClip.tenant_id == scope, MarketingClip.video_id == video_id
        ).delete()

    async def add_usage(self, usage: MarketingUsage) -> None:
        await usage.insert()

    # Cupo diario: un documento contador por (scope, día, tipo) en "marketing_quota".
    @staticmethod
    def _quota():
        return MarketingUsage.get_pymongo_collection().database["marketing_quota"]

    async def usage_on(self, scope: str, fecha: str, tipo: str) -> int:
        doc = await self._quota().find_one({"_id": f"{scope}:{fecha}:{tipo}"})
        return int(doc["n"]) if doc else 0

    async def reserve_quota(self, scope: str, fecha: str, tipo: str, cantidad: int, limite: int) -> bool:
        if cantidad > limite:
            return False
        try:
            # Solo coincide si queda cupo; si el doc existe y no hay cupo, el upsert
            # choca con el _id existente (DuplicateKeyError) = sin cupo.
            await self._quota().update_one(
                {"_id": f"{scope}:{fecha}:{tipo}", "n": {"$lte": limite - cantidad}},
                {"$inc": {"n": cantidad}},
                upsert=True,
            )
        except DuplicateKeyError:
            return False
        return True

    async def release_quota(self, scope: str, fecha: str, tipo: str, cantidad: int) -> None:
        await self._quota().update_one({"_id": f"{scope}:{fecha}:{tipo}"}, {"$inc": {"n": -cantidad}})
