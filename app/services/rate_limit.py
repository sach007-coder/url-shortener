import logging
import time

from redis.exceptions import RedisError

from app.config import settings
from app.redis_client import redis

log = logging.getLogger(__name__)


async def hit(identity: str) -> int | None:
    """Count one request in the current fixed window.

    Returns seconds until the window resets if the limit is exceeded, else None.
    Fails open: if Redis is down, requests are allowed rather than blocking link creation.
    """
    window = settings.rate_limit_window_seconds
    now = int(time.time())
    key = f"rl:{identity}:{now // window}"
    try:
        async with redis.pipeline(transaction=True) as pipe:
            pipe.incr(key)
            pipe.expire(key, window)
            count, _ = await pipe.execute()
    except RedisError:
        log.exception("rate limit check failed")
        return None
    if count > settings.rate_limit_requests:
        return window - now % window
    return None
