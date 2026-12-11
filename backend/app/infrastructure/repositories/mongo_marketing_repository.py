from beanie import PydanticObjectId

from app.domain.models.marketing import MarketingBrand, MarketingVideo
from app.domain.repositories.marketing_repository import MarketingRepository


def _oid(value: str) -> PydanticObjectId | None:
    try:
        return PydanticObjectId(value)
    except Exception:
        return None


class MongoMarketingRepository(MarketingRepository):
    async def get_brand(self, scope: str) -> MarketingBrand | None:
        return await MarketingBrand.find_one(MarketingBrand.tenant_id == scope)

    async def save_brand(self, brand: MarketingBrand) -> MarketingBrand:
        await brand.save()
        return brand

    async def list_videos(self, scope: str, limit: int = 50) -> list[MarketingVideo]:
        return (
            await MarketingVideo.find(MarketingVideo.tenant_id == scope)
            .sort(-MarketingVideo.created_at)
            .limit(limit)
            .to_list()
        )

    async def get_video(self, video_id: str, scope: str) -> MarketingVideo | None:
        oid = _oid(video_id)
        if oid is None:
            return None
        return await MarketingVideo.find_one(
            MarketingVideo.id == oid, MarketingVideo.tenant_id == scope
        )

    async def save_video(self, video: MarketingVideo) -> MarketingVideo:
        await video.save()
        return video

    async def delete_video(self, video_id: str, scope: str) -> bool:
        video = await self.get_video(video_id, scope)
        if video is None:
            return False
        await video.delete()
        return True
