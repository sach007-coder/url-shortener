import logging
from datetime import datetime

from pydantic import BaseModel
from redis.exceptions import RedisError

from app.config import settings
from app.redis_client import redis

log = logging.getLogger(__name__)


class CachedLink(BaseModel):
    id: int
    url: str
    expires_at: datetime | None


def _key(code: str) -> str:
    return f"link:{code}"


# Cache errors are logged and treated as a miss: Redis being down must not break redirects.


async def get_link(code: str) -> CachedLink | None:
    if not settings.cache_enabled:
        return None
    try:
        raw = await redis.get(_key(code))
    except RedisError:
        log.exception("cache get failed")
        return None
    return CachedLink.model_validate_json(raw) if raw else None


async def set_link(code: str, link: CachedLink) -> None:
    if not settings.cache_enabled:
        return
    try:
        await redis.set(_key(code), link.model_dump_json(), ex=settings.cache_ttl_seconds)
    except RedisError:
        log.exception("cache set failed")


async def invalidate(code: str) -> None:
    try:
        await redis.delete(_key(code))
    except RedisError:
        log.exception("cache invalidate failed")
