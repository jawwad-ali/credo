"""Creating a payment when Stripe says no, or says nothing."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from httpx import AsyncClient, Response
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.accounts.constants import DEMO_CUSTOMER_ACCOUNT_ID
from app.idempotency.models import IdempotencyKey
from app.payments.models import Payment, PaymentStatus
from app.payments.stripe_gateway import PaymentProviderError, ProviderRejectedError


async def _pay(client: AsyncClient, key: str) -> Response:
    body = {
        "amount_minor": 1500,
        "currency": "USD",
        "customer_account_id": str(DEMO_CUSTOMER_ACCOUNT_ID),
    }
    return await client.post("/api/v1/payments", json=body, headers={"Idempotency-Key": key})


async def _payments(session: AsyncSession) -> list[tuple[uuid.UUID, PaymentStatus, str | None]]:
    stmt = select(Payment.id, Payment.status, Payment.stripe_payment_intent_id)
    return list((await session.execute(stmt)).tuples().all())


async def test_a_refusal_is_answered_as_one_and_remembered(
    api_client: AsyncClient, session: AsyncSession, gateway: Any
) -> None:
    gateway.intent_error = ProviderRejectedError("Amount must be at least $0.50 usd")

    refused = await _pay(api_client, "no")
    gateway.intent_error = None
    again = await _pay(api_client, "no")

    assert refused.status_code == again.status_code == 422
    assert "at least" in refused.json()["detail"]
    assert [(status, intent) for _, status, intent in await _payments(session)] == [
        (PaymentStatus.failed, None)
    ]


async def test_no_answer_is_not_a_failure_and_the_same_key_finishes_it(
    api_client: AsyncClient, session: AsyncSession, gateway: Any
) -> None:
    gateway.intent_error = PaymentProviderError("read timed out")

    lost = await _pay(api_client, "lost")

    assert lost.status_code == 502
    assert "timed out" not in lost.text  # Stripe's own words are logged, not returned
    [(payment_id, status, _)] = await _payments(session)
    assert status is PaymentStatus.created

    an_older = datetime.now(tz=UTC) - timedelta(minutes=2)
    await session.execute(update(IdempotencyKey).values(created_at=an_older))
    await session.commit()
    gateway.intent_error = None
    retried = await _pay(api_client, "lost")

    assert retried.status_code == 201
    assert retried.json()["id"] == str(payment_id)
    assert len(await _payments(session)) == 1
