"""Rate limiting against a real Redis, on its own and through the API."""

import asyncio

import pytest
from httpx import AsyncClient
from redis.asyncio import Redis
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.accounts.constants import DEMO_CUSTOMER_ACCOUNT_ID
from app.core.rate_limit import RateLimiter
from app.payments.models import Payment

_BALANCE_URL = f"/api/v1/accounts/{DEMO_CUSTOMER_ACCOUNT_ID}/balance"


async def test_blocks_after_the_limit(redis_client: Redis) -> None:
    limiter = RateLimiter(redis_client, limit=3, window_seconds=60)

    assert [await limiter.hit("a") for _ in range(3)] == [None, None, None]
    retry_after = await limiter.hit("a")

    assert retry_after is not None and 0 < retry_after <= 60
    assert await limiter.hit("b") is None  # another caller has its own count


async def test_concurrent_requests_cannot_exceed_the_limit(redis_client: Redis) -> None:
    limiter = RateLimiter(redis_client, limit=5, window_seconds=60)

    results = await asyncio.gather(*(limiter.hit("a") for _ in range(20)))

    assert results.count(None) == 5


async def test_a_new_window_allows_requests_again(redis_client: Redis) -> None:
    limiter = RateLimiter(redis_client, limit=1, window_seconds=1)
    assert await limiter.hit("a") is None
    assert await limiter.hit("a") is not None

    await asyncio.sleep(1.1)

    assert await limiter.hit("a") is None


async def test_api_answers_429_and_stores_nothing(
    api_client: AsyncClient, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("RATE_LIMIT_REQUESTS", "2")
    assert (await api_client.get(_BALANCE_URL)).status_code == 200
    assert (await api_client.get(_BALANCE_URL)).status_code == 200

    blocked = await api_client.post(
        "/api/v1/payments",
        json={
            "amount_minor": 1000,
            "currency": "USD",
            "customer_account_id": str(DEMO_CUSTOMER_ACCOUNT_ID),
        },
        headers={"Idempotency-Key": "limited-1"},
    )

    assert blocked.status_code == 429  # one budget across all endpoints
    assert int(blocked.headers["Retry-After"]) > 0
    assert await session.scalar(select(func.count()).select_from(Payment)) == 0


async def test_wrong_key_does_not_use_up_the_budget(
    api_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("RATE_LIMIT_REQUESTS", "1")
    for _ in range(3):
        wrong = await api_client.get(_BALANCE_URL, headers={"Authorization": "Bearer nope"})
        assert wrong.status_code == 401

    assert (await api_client.get(_BALANCE_URL)).status_code == 200


async def test_webhooks_and_health_are_not_limited(
    api_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("RATE_LIMIT_REQUESTS", "1")

    for _ in range(3):
        # Unsigned, so rejected as 400, but never throttled: Stripe must get through.
        webhook = await api_client.post("/api/v1/webhooks/stripe", content=b"{}")
        assert webhook.status_code == 400
        assert (await api_client.get("/healthz")).status_code == 200
