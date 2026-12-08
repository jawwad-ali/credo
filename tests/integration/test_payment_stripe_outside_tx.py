"""POST /payments with the Stripe call made outside any database transaction.

Three things must hold: no database connection is held while Stripe is called, a
retry after Stripe failed finishes the same payment instead of creating a second
one, and a retry that arrives while the first attempt is still fresh gets 409.
"""

from collections.abc import AsyncGenerator
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from redis.asyncio import Redis
from sqlalchemy import event, func, select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.accounts.constants import DEMO_CUSTOMER_ACCOUNT_ID
from app.cache.redis import get_redis
from app.core.config import Settings, get_settings
from app.core.security import hash_api_key
from app.db.session import get_db
from app.idempotency.service import build_fingerprint
from app.main import create_app
from app.payments.models import Payment
from app.payments.schemas import CreatePaymentRequest
from app.payments.service import payment_id_for
from app.payments.stripe_gateway import (
    PaymentIntentResult,
    StripeGateway,
    get_payment_gateway,
)

_API_KEY = "test-key"


class _ScriptedGateway(StripeGateway):
    """Records each PaymentIntent request; fails it when the test says so."""

    def __init__(self, settings: Settings) -> None:
        super().__init__(settings)
        self.calls: list[str] = []
        self.fail_next = False
        self.seen_connections: list[int] = []
        self.open_connections = 0

    async def create_payment_intent(
        self,
        *,
        amount_minor: int,
        currency: str,
        idempotency_key: str,
        metadata: dict[str, str],
    ) -> PaymentIntentResult:
        self.seen_connections.append(self.open_connections)
        self.calls.append(idempotency_key)
        if self.fail_next:
            self.fail_next = False
            raise RuntimeError("stripe timed out")
        intent_id = f"pi_scripted_{metadata['payment_id']}"
        return PaymentIntentResult(
            id=intent_id, client_secret=f"{intent_id}_secret", status="requires_payment_method"
        )


@pytest.fixture
def gateway() -> _ScriptedGateway:
    return _ScriptedGateway(Settings(stripe_secret_key="sk_test_fake"))


@pytest.fixture
async def client(
    db_engine: AsyncEngine, redis_client: Redis, gateway: _ScriptedGateway
) -> AsyncGenerator[AsyncClient, None]:
    """An API whose Stripe gateway is this test's own, so its calls can be observed.

    Also counts database connections taken and not yet returned, which is how the
    test checks that none is held during the Stripe call.
    """
    counts = {"open": 0}

    def _taken(*_: Any) -> None:
        counts["open"] += 1

    def _returned(*_: Any) -> None:
        counts["open"] -= 1

    event.listen(db_engine.sync_engine, "checkout", _taken)
    event.listen(db_engine.sync_engine, "checkin", _returned)

    original = _ScriptedGateway.create_payment_intent

    async def _observed(self: _ScriptedGateway, **kwargs: Any) -> PaymentIntentResult:
        self.open_connections = counts["open"]
        return await original(self, **kwargs)

    _ScriptedGateway.create_payment_intent = _observed  # type: ignore[method-assign]

    app = create_app()
    factory = async_sessionmaker(db_engine, expire_on_commit=False)

    async def _db() -> AsyncGenerator[AsyncSession, None]:
        async with factory() as request_session:
            yield request_session

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_settings] = lambda: Settings(api_key_hash=hash_api_key(_API_KEY))
    app.dependency_overrides[get_payment_gateway] = lambda: gateway
    app.dependency_overrides[get_redis] = lambda: redis_client

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
            headers={"Authorization": f"Bearer {_API_KEY}"},
        ) as http:
            yield http
    finally:
        _ScriptedGateway.create_payment_intent = original  # type: ignore[method-assign]
        event.remove(db_engine.sync_engine, "checkout", _taken)
        event.remove(db_engine.sync_engine, "checkin", _returned)


def _body(amount_minor: int = 1000) -> dict[str, object]:
    return {
        "amount_minor": amount_minor,
        "currency": "USD",
        "customer_account_id": str(DEMO_CUSTOMER_ACCOUNT_ID),
    }


async def test_no_connection_is_held_during_the_stripe_call(
    client: AsyncClient, gateway: _ScriptedGateway
) -> None:
    resp = await client.post(
        "/api/v1/payments", json=_body(), headers={"Idempotency-Key": "no-hold-1"}
    )

    assert resp.status_code == 201
    assert gateway.seen_connections == [0]


async def test_retry_after_stripe_failed_finishes_the_same_payment(
    client: AsyncClient, session: AsyncSession, gateway: _ScriptedGateway
) -> None:
    headers = {"Idempotency-Key": "retry-1"}
    gateway.fail_next = True

    # The test client re-raises server exceptions, so this is what a 500 looks like here.
    with pytest.raises(RuntimeError, match="stripe timed out"):
        await client.post("/api/v1/payments", json=_body(), headers=headers)

    # A retry straight away is refused: the first attempt could still be running.
    too_soon = await client.post("/api/v1/payments", json=_body(), headers=headers)
    assert too_soon.status_code == 409

    # Time passes: the first attempt is now clearly dead, so the retry may resume it.
    await session.execute(
        text("UPDATE idempotency_keys SET created_at = now() - interval '5 minutes'")
    )
    await session.commit()

    retried = await client.post("/api/v1/payments", json=_body(), headers=headers)

    assert retried.status_code == 201
    assert retried.json()["id"] == str(payment_id_for("retry-1"))
    assert gateway.calls == ["retry-1", "retry-1"]  # same key sent to Stripe both times
    count = (await session.execute(select(func.count()).select_from(Payment))).scalar_one()
    assert count == 1
    stored = await session.scalar(text("SELECT response_status FROM idempotency_keys"))
    assert stored == 201


async def test_a_fresh_in_progress_key_gets_409_and_no_stripe_call(
    client: AsyncClient, session: AsyncSession, gateway: _ScriptedGateway
) -> None:
    # Another request holds the key: reserved just now, no response yet. The
    # fingerprint is the real one, or the test would pass for the wrong reason.
    body = CreatePaymentRequest.model_validate(_body())
    fingerprint = build_fingerprint("POST", "/api/v1/payments", body.model_dump_json().encode())
    await session.execute(
        text(
            "INSERT INTO idempotency_keys (key, request_fingerprint, created_at, expires_at) "
            "VALUES ('busy-1', :fp, now(), now() + interval '1 day')"
        ),
        {"fp": fingerprint},
    )
    await session.commit()

    resp = await client.post(
        "/api/v1/payments", json=_body(), headers={"Idempotency-Key": "busy-1"}
    )

    assert resp.status_code == 409
    assert gateway.calls == []
