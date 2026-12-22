import logging
import time

from redis.exceptions import RedisError

from app.config import settings
from app.redis_client import redis

log = logging.getLogger(__name__)


async def publish(link_id: int, referrer: str | None, user_agent: str | None) -> None:
    """Append a click event to the stream. Best-effort: errors are logged, never raised."""
    try:
        await redis.xadd(
            settings.click_stream,
            {
                "link_id": link_id,
                "ts": int(time.time() * 1000),
                "referrer": (referrer or "")[:2048],
                "ua": (user_agent or "")[:512],
            },
            maxlen=settings.click_stream_maxlen,
            approximate=True,
        )
    except RedisError:
        log.exception("click publish failed")
