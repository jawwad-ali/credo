"""Per-API-key rate limiting, counted in Redis (spec section 17).

Fixed window: a key's first request opens a window, every request in it adds one,
and Redis deletes the counter when the window expires. Simple, but a client can
send up to twice the limit in a short burst across a window edge.

The count lives in Redis so that all API processes share it.

If Redis is unreachable the request is ALLOWED. The limiter protects capacity; it
is not what keeps money correct (idempotency and the ledger live in Postgres), so
a Redis outage should not stop payments. (``/readyz`` still reports Redis down.)
"""

import logging
from typing import Annotated

from fastapi import Depends, HTTPException, status
from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.cache.redis import get_redis
from app.core.config import Settings, get_settings
from app.core.security import require_api_key

logger = logging.getLogger(__name__)


class RateLimiter:
    def __init__(self, redis: Redis, *, limit: int, window_seconds: int) -> None:
        self._redis = redis
        self._limit = limit
        self._window_seconds = window_seconds

    async def hit(self, identity: str) -> int | None:
        """Count one request. None if allowed, else seconds until it may retry."""
        key = f"ratelimit:{identity}"
        try:
            # MULTI/EXEC: the three commands run as one, so concurrent requests
            # cannot slip between them, and a counter never exists without expiry.
            async with self._redis.pipeline(transaction=True) as pipe:
                pipe.set(key, 0, ex=self._window_seconds, nx=True)  # open a window if none
                pipe.incr(key)
                pipe.ttl(key)
                _, count, ttl = await pipe.execute()
        except RedisError:
            logger.warning("rate_limit_skipped: Redis unavailable", exc_info=True)
            return None
        if count <= self._limit:
            return None
        return max(int(ttl), 1)


async def enforce_rate_limit(
    # The stored hash identifies the caller; the raw key never reaches Redis.
    key_hash: Annotated[str, Depends(require_api_key)],
    settings: Annotated[Settings, Depends(get_settings)],
    redis: Annotated[Redis, Depends(get_redis)],
) -> None:
    """FastAPI dependency: answer 429 once a key has used up its window."""
    limiter = RateLimiter(
        redis,
        limit=settings.rate_limit_requests,
        window_seconds=settings.rate_limit_window_seconds,
    )
    retry_after = await limiter.hit(key_hash)
    if retry_after is not None:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded",
            headers={"Retry-After": str(retry_after)},
        )
