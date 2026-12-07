"""A broken Redis must neither block nor stall requests. No Docker needed."""

import asyncio
import time

from app.cache.redis import build_redis
from app.core.rate_limit import RateLimiter


async def _hit(url: str) -> tuple[int | None, float]:
    client = build_redis(url)
    started = time.perf_counter()
    try:
        result = await RateLimiter(client, limit=1, window_seconds=60).hit("a")
    finally:
        await client.aclose()
    return result, time.perf_counter() - started


async def test_unreachable_redis_allows_the_request() -> None:
    result, _ = await _hit("redis://127.0.0.1:1/0")  # nothing listens on port 1

    assert result is None


async def test_hung_redis_is_given_up_on_quickly() -> None:
    release = asyncio.Event()

    async def _never_reply(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await release.wait()
        writer.close()

    server = await asyncio.start_server(_never_reply, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    try:
        result, seconds = await _hit(f"redis://127.0.0.1:{port}/0")
    finally:
        release.set()
        server.close()
        await server.wait_closed()

    assert result is None
    assert seconds < 3
