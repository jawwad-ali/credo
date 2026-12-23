"""Refunds against a real Postgres.

The path is the real one: the API holds the money and asks (a fake) Stripe, a signed
webhook reports the outcome, and the ledger is written from the outbox events by the
same projector the ledger worker runs.

A $100.00 payment is used throughout: the platform fee is $4.20 and the merchant's
share $95.80. Balances are signed: money owed to someone is negative.
"""

import asyncio
import hashlib
import hmac
import json
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from httpx import AsyncClient, Response
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.accounts.constants import (
    CASH_ACCOUNT_ID,
    DEMO_CUSTOMER_ACCOUNT_ID,
    DEMO_MERCHANT_ACCOUNT_ID,
    FEES_ACCOUNT_ID,
)
from app.accounts.models import AccountBalance
from app.consumers.ledger_projector import LedgerProjector
from app.events.schemas import PaymentEvent
from app.idempotency.models import IdempotencyKey
from app.ledger.service import LedgerService
from app.outbox.models import OutboxEvent
from app.payments.models import Payment, PaymentStatus, Refund, RefundStatus
from app.payments.stripe_gateway import PaymentProviderError, ProviderRejectedError
from app.webhooks.models import WebhookEvent

# Must match the webhook secret the test gateway is built with (see conftest).
_WEBHOOK_SECRET = "whsec_test_secret"
_WEBHOOK_URL = "/api/v1/webhooks/stripe"


async def _deliver(client: AsyncClient, kind: str, obj: dict[str, Any]) -> Response:
    """One Stripe event, signed as Stripe signs it, with a new event id every time."""
    payload = json.dumps(
        {"id": f"evt_{uuid.uuid4().hex}", "type": kind, "data": {"object": obj}}
    ).encode()
    timestamp = int(time.time())
    signature = hmac.new(
        _WEBHOOK_SECRET.encode(), f"{timestamp}.{payload.decode()}".encode(), hashlib.sha256
    ).hexdigest()
    headers = {"Stripe-Signature": f"t={timestamp},v1={signature}"}
    return await client.post(_WEBHOOK_URL, content=payload, headers=headers)


def _stripe_refund(
    intent_id: str, stripe_id: str, amount: int, status: str = "succeeded", **extra: Any
) -> dict[str, Any]:
    return {
        "id": stripe_id,
        "object": "refund",
        "payment_intent": intent_id,
        "amount": amount,
        "currency": "usd",
        "status": status,
        "metadata": {},
        **extra,
    }


async def _create(client: AsyncClient) -> tuple[uuid.UUID, str]:
    response = await client.post(
        "/api/v1/payments",
        json={
            "amount_minor": 10_000,
            "currency": "USD",
            "customer_account_id": str(DEMO_CUSTOMER_ACCOUNT_ID),
        },
        headers={"Idempotency-Key": f"pay-{uuid.uuid4()}"},
    )
    assert response.status_code == 201
    return uuid.UUID(response.json()["id"]), response.json()["stripe_payment_intent_id"]


async def _paid(client: AsyncClient, session: AsyncSession) -> tuple[uuid.UUID, str]:
    """A succeeded payment with its capture in the ledger."""
    payment_id, intent_id = await _create(client)
    await _deliver(client, "payment_intent.succeeded", {"id": intent_id, "status": "succeeded"})
    await _project(session)
    return payment_id, intent_id


async def _project(session: AsyncSession) -> None:
    """What the ledger worker does; events it has already seen change nothing."""
    rows = (await session.execute(select(OutboxEvent).order_by(OutboxEvent.created_at))).scalars()
    for payload in [row.payload for row in rows]:
        await LedgerProjector(session).process(PaymentEvent.model_validate(payload))


async def _refund(
    client: AsyncClient, payment_id: uuid.UUID, amount: int | None = None, key: str | None = None
) -> Response:
    return await client.post(
        f"/api/v1/payments/{payment_id}/refund",
        json=None if amount is None else {"amount_minor": amount},
        headers={"Idempotency-Key": key or f"refund-{uuid.uuid4()}"},
    )


async def _confirm(
    client: AsyncClient, intent_id: str, response: Response, status: str = "succeeded"
) -> Response:
    body = response.json()
    obj = _stripe_refund(intent_id, body["stripe_refund_id"], body["amount_minor"], status)
    return await _deliver(client, "refund.updated", obj)


async def _status(session: AsyncSession, payment_id: uuid.UUID) -> PaymentStatus:
    stmt = select(Payment.status).where(Payment.id == payment_id)
    return (await session.execute(stmt)).scalar_one()


async def _balances(session: AsyncSession) -> tuple[int, int, int]:
    """(cash, merchant, platform fees)"""
    stmt = select(AccountBalance.account_id, AccountBalance.balance_minor)
    found = dict((await session.execute(stmt)).tuples().all())
    return found[CASH_ACCOUNT_ID], found[DEMO_MERCHANT_ACCOUNT_ID], found[FEES_ACCOUNT_ID]


async def _age_keys(session: AsyncSession, age: timedelta) -> None:
    await session.execute(update(IdempotencyKey).values(created_at=datetime.now(tz=UTC) - age))
    await session.commit()


async def _refunds(session: AsyncSession) -> list[tuple[int, RefundStatus]]:
    stmt = select(Refund.amount_minor, Refund.status).order_by(Refund.created_at)
    return list((await session.execute(stmt)).tuples().all())


async def _events(session: AsyncSession, event_type: str) -> int:
    stmt = select(func.count()).select_from(OutboxEvent).where(OutboxEvent.event_type == event_type)
    return (await session.execute(stmt)).scalar_one()


async def test_full_refund_returns_everything_and_keeps_the_fee(
    api_client: AsyncClient, session: AsyncSession
) -> None:
    payment_id, intent_id = await _paid(api_client, session)

    response = await _refund(api_client, payment_id)

    assert response.status_code == 201
    assert response.json()["amount_minor"] == 10_000
    assert response.json()["status"] == "pending"
    # Asking is not the same as done: nothing changes until Stripe reports it.
    assert await _status(session, payment_id) is PaymentStatus.succeeded

    assert (await _confirm(api_client, intent_id, response)).status_code == 200
    await _project(session)

    assert await _status(session, payment_id) is PaymentStatus.refunded
    # The customer has it all back; the merchant now owes the $4.20 the platform kept.
    assert await _balances(session) == (0, 420, -420)


async def test_partial_refunds_add_up_to_a_full_one(
    api_client: AsyncClient, session: AsyncSession
) -> None:
    payment_id, intent_id = await _paid(api_client, session)

    await _confirm(api_client, intent_id, await _refund(api_client, payment_id, 2_000))
    await _project(session)
    assert await _status(session, payment_id) is PaymentStatus.partially_refunded
    assert await _balances(session) == (8_000, -7_580, -420)

    rest = await _refund(api_client, payment_id)  # no amount: all that is left
    assert rest.json()["amount_minor"] == 8_000
    await _confirm(api_client, intent_id, rest)
    await _project(session)
    assert await _status(session, payment_id) is PaymentStatus.refunded
    assert await _balances(session) == (0, 420, -420)

    assert (await _refund(api_client, payment_id, 1)).status_code == 409


async def test_money_held_by_an_unconfirmed_refund_cannot_be_refunded_again(
    api_client: AsyncClient, session: AsyncSession
) -> None:
    payment_id, _ = await _paid(api_client, session)
    assert (await _refund(api_client, payment_id, 9_000)).status_code == 201

    too_much = await _refund(api_client, payment_id, 2_000)

    assert too_much.status_code == 422
    assert "Only 10.00 USD" in too_much.json()["detail"]
    assert (await _refund(api_client, payment_id, 1_000)).status_code == 201


async def test_two_requests_at_once_cannot_both_take_the_money(
    api_client: AsyncClient, session: AsyncSession
) -> None:
    payment_id, _ = await _paid(api_client, session)

    responses = await asyncio.gather(*(_refund(api_client, payment_id) for _ in range(2)))

    assert sorted(r.status_code for r in responses) == [201, 422]
    assert await _refunds(session) == [(10_000, RefundStatus.pending)]


async def test_same_key_gives_back_the_same_refund(
    api_client: AsyncClient, session: AsyncSession
) -> None:
    payment_id, _ = await _paid(api_client, session)

    first = await _refund(api_client, payment_id, 2_000, key="once")
    again = await _refund(api_client, payment_id, 2_000, key="once")
    different = await _refund(api_client, payment_id, 3_000, key="once")

    assert again.status_code == 201
    assert again.json() == first.json()
    assert different.status_code == 409
    assert await _refunds(session) == [(2_000, RefundStatus.pending)]


async def test_bad_requests_change_nothing(api_client: AsyncClient, session: AsyncSession) -> None:
    payment_id, _ = await _paid(api_client, session)
    url = f"/api/v1/payments/{payment_id}/refund"
    key = {"Idempotency-Key": "bad"}

    # A misspelt field or a body that is not JSON must never become a full refund.
    misspelt = await api_client.post(url, json={"amount": 500}, headers=key)
    form = await api_client.post(url, data={"amount_minor": "500"}, headers=key)
    zero = await api_client.post(url, json={"amount_minor": 0}, headers=key)
    negative = await api_client.post(url, json={"amount_minor": -5}, headers=key)
    no_key = await api_client.post(url, json={})
    untyped = await api_client.post(url, content=b'{"amount": 500}', headers=key)
    assert untyped.status_code == 422
    unknown = await _refund(api_client, uuid.uuid4())
    unpaid_id, _ = await _create(api_client)
    unpaid = await _refund(api_client, unpaid_id)

    assert [r.status_code for r in (misspelt, form, zero, negative)] == [422, 422, 422, 422]
    assert [no_key.status_code, unknown.status_code, unpaid.status_code] == [400, 404, 409]
    assert await _refunds(session) == []
    # A refused request does not use up its key.
    assert (await _refund(api_client, payment_id, 500, key="bad")).status_code == 201


async def test_when_stripe_says_no_the_money_is_free_again(
    api_client: AsyncClient, session: AsyncSession, gateway: Any
) -> None:
    payment_id, _ = await _paid(api_client, session)
    gateway.refund_error = ProviderRejectedError("Charge has already been refunded.")

    refused = await _refund(api_client, payment_id, key="no")
    replayed = await _refund(api_client, payment_id, key="no")

    assert refused.status_code == replayed.status_code == 422
    assert "already been refunded" in refused.json()["detail"]
    assert await _refunds(session) == [(10_000, RefundStatus.failed)]
    gateway.refund_error = None
    assert (await _refund(api_client, payment_id)).status_code == 201


async def test_no_answer_from_stripe_is_retried_with_the_same_key(
    api_client: AsyncClient, session: AsyncSession, gateway: Any
) -> None:
    payment_id, _ = await _paid(api_client, session)
    gateway.refund_error = PaymentProviderError("connection reset")

    lost = await _refund(api_client, payment_id, key="lost")
    too_soon = await _refund(api_client, payment_id, key="lost")

    assert lost.status_code == 502
    assert "connection reset" not in lost.text
    assert too_soon.status_code == 409
    assert await _refunds(session) == [(10_000, RefundStatus.pending)]  # still holds the money

    await _age_keys(session, timedelta(minutes=2))
    gateway.refund_error = None

    assert (await _refund(api_client, payment_id, key="lost")).status_code == 201
    assert await _refunds(session) == [(10_000, RefundStatus.pending)]


async def test_a_retry_after_the_webhook_does_not_ask_stripe_again(
    api_client: AsyncClient, session: AsyncSession, gateway: Any
) -> None:
    payment_id, intent_id = await _paid(api_client, session)
    gateway.refund_error = PaymentProviderError("timed out")
    await _refund(api_client, payment_id, key="lost")
    # Stripe did make the refund; its webhook carries the id we sent with the request.
    refund_id = (await session.execute(select(Refund.id))).scalar_one()
    obj = _stripe_refund(intent_id, "re_made_anyway", 10_000)
    obj["metadata"] = {"refund_id": str(refund_id)}
    await _deliver(api_client, "refund.created", obj)
    await _age_keys(session, timedelta(days=3))

    # The fake still raises if asked, so a 201 means Stripe was left alone.
    retried = await _refund(api_client, payment_id, key="lost")

    assert retried.status_code == 201
    assert retried.json()["status"] == "succeeded"
    assert retried.json()["stripe_refund_id"] == "re_made_anyway"
    assert await _refunds(session) == [(10_000, RefundStatus.succeeded)]


async def test_an_old_unanswered_attempt_is_not_sent_again(
    api_client: AsyncClient, session: AsyncSession, gateway: Any
) -> None:
    payment_id, _ = await _paid(api_client, session)
    gateway.refund_error = PaymentProviderError("timed out")
    await _refund(api_client, payment_id, key="old")
    await _age_keys(session, timedelta(days=2))
    gateway.refund_error = None

    retried = await _refund(api_client, payment_id, key="old")

    assert retried.status_code == 409
    assert await _refunds(session) == [(10_000, RefundStatus.pending)]


async def test_two_events_for_one_refund_post_it_once(
    api_client: AsyncClient, session: AsyncSession
) -> None:
    payment_id, intent_id = await _paid(api_client, session)
    body = (await _refund(api_client, payment_id)).json()
    obj = _stripe_refund(intent_id, body["stripe_refund_id"], 10_000)

    await asyncio.gather(
        _deliver(api_client, "refund.created", obj), _deliver(api_client, "refund.updated", obj)
    )

    assert await _events(session, "PaymentRefunded") == 1
    await _project(session)
    assert await _balances(session) == (0, 420, -420)


async def test_a_refund_the_bank_turns_down_is_reversed(
    api_client: AsyncClient, session: AsyncSession
) -> None:
    payment_id, intent_id = await _paid(api_client, session)
    response = await _refund(api_client, payment_id)
    await _confirm(api_client, intent_id, response)
    await _project(session)

    await _confirm(api_client, intent_id, response, status="failed")
    await _project(session)
    # Stripe does not keep events in order: an older "succeeded" may still arrive.
    await _confirm(api_client, intent_id, response)
    await _project(session)

    assert await _status(session, payment_id) is PaymentStatus.succeeded
    assert await _balances(session) == (10_000, -9_580, -420)
    assert await _refunds(session) == [(10_000, RefundStatus.failed)]
    # The money returning is not a second payment from the customer.
    assert await LedgerService(session).captured_totals([payment_id]) == {payment_id: 10_000}
    assert (await _refund(api_client, payment_id)).status_code == 201


async def test_a_refund_made_in_the_stripe_dashboard_is_recorded(
    api_client: AsyncClient, session: AsyncSession
) -> None:
    payment_id, intent_id = await _paid(api_client, session)

    obj = _stripe_refund(intent_id, "re_from_dashboard", 2_500)
    assert (await _deliver(api_client, "refund.created", obj)).status_code == 200
    await _project(session)

    assert await _status(session, payment_id) is PaymentStatus.partially_refunded
    assert await _refunds(session) == [(2_500, RefundStatus.succeeded)]
    assert await _balances(session) == (7_500, -7_080, -420)


async def test_a_refund_reported_before_the_success_is_asked_for_again(
    api_client: AsyncClient, session: AsyncSession
) -> None:
    _, intent_id = await _create(api_client)
    obj = _stripe_refund(intent_id, "re_early", 2_500)

    response = await _deliver(api_client, "refund.created", obj)

    assert response.status_code == 409  # not 200, so Stripe sends it again
    assert await _refunds(session) == []
    stmt = select(func.count()).select_from(WebhookEvent)
    assert (await session.execute(stmt)).scalar_one() == 0


async def test_a_late_success_event_does_not_undo_a_refund(
    api_client: AsyncClient, session: AsyncSession
) -> None:
    payment_id, intent_id = await _paid(api_client, session)
    await _confirm(api_client, intent_id, await _refund(api_client, payment_id))

    await _deliver(api_client, "payment_intent.succeeded", {"id": intent_id, "status": "succeeded"})

    assert await _status(session, payment_id) is PaymentStatus.refunded
    assert await _events(session, "PaymentSucceeded") == 1
