"""Async Redis client.

A single client (with its own connection pool) is shared across the process.
Redis backs the idempotency fast-path and per-key rate limiting in later
phases; here it is wired up and exposed to the readiness check.
"""

from redis.asyncio import Redis

from app.core.config import get_settings

_settings = get_settings()

# decode_responses=True returns str instead of bytes, which is what we want for
# JSON/idempotency values.
_redis: Redis = Redis.from_url(_settings.redis_url, decode_responses=True)


def get_redis() -> Redis:
    """Return the process-wide async Redis client."""
    return _redis


async def ping_redis() -> None:
    """Confirm Redis is reachable; raises on failure."""
    await _redis.ping()


async def close_redis() -> None:
    """Close the Redis connection pool on application shutdown."""
    await _redis.aclose()
