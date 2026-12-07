"""Async Redis client.

A single client (with its own connection pool) is shared across the process.
Redis backs the idempotency fast-path and per-key rate limiting in later
phases; here it is wired up and exposed to the readiness check.
"""

from redis.asyncio import Redis

from app.core.config import get_settings

_settings = get_settings()

_TIMEOUT_SECONDS = 0.5


def build_redis(url: str) -> Redis:
    """A client that gives up quickly: a hung Redis must not hang API requests."""
    # decode_responses=True returns str instead of bytes, which is what we want
    # for JSON/idempotency values.
    client: Redis = Redis.from_url(
        url,
        decode_responses=True,
        socket_connect_timeout=_TIMEOUT_SECONDS,
        socket_timeout=_TIMEOUT_SECONDS,
    )
    return client


_redis: Redis = build_redis(_settings.redis_url)


def get_redis() -> Redis:
    """Return the process-wide async Redis client."""
    return _redis


async def ping_redis() -> None:
    """Confirm Redis is reachable; raises on failure."""
    await _redis.ping()


async def close_redis() -> None:
    """Close the Redis connection pool on application shutdown."""
    await _redis.aclose()
