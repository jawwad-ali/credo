"""Integration tests for POST /webhooks/stripe (Phase 3), against a real Postgres.

From Phase 3 the webhook no longer posts the ledger inline. On success it flips
the payment to ``succeeded`` and writes ONE PaymentSucceeded row to the outbox
(unpublished, no ledger yet — the relay + consumer handle that later). A duplicate
delivery is still ignored, and a bad signature is still rejected. Payloads are
signed locally exactly as Stripe signs them, so signature verification is real.
"""

import hashlib
import hmac
import json
import time
import uuid
from typing import Any

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.accounts.constants import DEMO_CUSTOMER_ACCOUNT_ID
from app.ledger.models import LedgerEntry
from app.outbox.models import OutboxEvent

# Must match the webhook secret the test gateway is built with (see conftest).
_WEBHOOK_SECRET = "whsec_test_secret"


def _payment_body(amount_minor: int = 1000) -> dict[str, object]:
    return {
        "amount_minor": amount_minor,
        "currency": "USD",
        "customer_account_id": str(DEMO_CUSTOMER_ACCOUNT_ID),
    }


def _succeeded_event(event_id: str, intent_id: str) -> dict[str, Any]:
    return {
        "id": event_id,
        "type": "payment_intent.succeeded",
        "data": {"object": {"id": intent_id, "status": "succeeded"}},
    }


def _sign(event: dict[str, Any]) -> tuple[bytes, dict[str, str]]:
    payload = json.dumps(event).encode()
    timestamp = int(time.time())
    signed_payload = f"{timestamp}.{payload.decode()}".encode()
    signature = hmac.new(_WEBHOOK_SECRET.encode(), signed_payload, hashlib.sha256).hexdigest()
    return payload, {"Stripe-Signature": f"t={timestamp},v1={signature}"}


async def _create_payment(api_client: AsyncClient, key: str) -> tuple[uuid.UUID, str]:
    resp = await api_client.post(
        "/api/v1/payments", json=_payment_body(1000), headers={"Idempotency-Key": key}
    )
    assert resp.status_code == 201
    data = resp.json()
    return uuid.UUID(data["id"]), data["stripe_payment_intent_id"]


async def test_succeeded_webhook_records_outbox_event(
    api_client: AsyncClient, session: AsyncSession
) -> None:
    payment_id, intent_id = await _create_payment(api_client, "wh-1")

    payload, headers = _sign(_succeeded_event("evt_ok_1", intent_id))
    resp = await api_client.post("/api/v1/webhooks/stripe", content=payload, headers=headers)
    assert resp.status_code == 200

    fetched = await api_client.get(f"/api/v1/payments/{payment_id}")
    assert fetched.json()["status"] == "succeeded"

    # Exactly one event written to the outbox, not yet published.
    outbox = (
        (await session.execute(select(OutboxEvent).where(OutboxEvent.aggregate_id == payment_id)))
        .scalars()
        .all()
    )
    assert len(outbox) == 1
    assert outbox[0].event_type == "PaymentSucceeded"
    assert outbox[0].published_at is None

    # The ledger is NOT posted here anymore — that is the consumer's job (Part 5).
    ledger = (
        (await session.execute(select(LedgerEntry).where(LedgerEntry.payment_id == payment_id)))
        .scalars()
        .all()
    )
    assert ledger == []


async def test_duplicate_webhook_is_ignored(api_client: AsyncClient, session: AsyncSession) -> None:
    payment_id, intent_id = await _create_payment(api_client, "wh-dup")
    payload, headers = _sign(_succeeded_event("evt_dup", intent_id))

    first = await api_client.post("/api/v1/webhooks/stripe", content=payload, headers=headers)
    second = await api_client.post("/api/v1/webhooks/stripe", content=payload, headers=headers)
    assert first.status_code == second.status_code == 200
    assert first.json()["result"] == "processed"
    assert second.json()["result"] == "duplicate"

    outbox = (
        (await session.execute(select(OutboxEvent).where(OutboxEvent.aggregate_id == payment_id)))
        .scalars()
        .all()
    )
    assert len(outbox) == 1  # one event emitted, not doubled


async def test_bad_signature_is_rejected(api_client: AsyncClient) -> None:
    payload = json.dumps(_succeeded_event("evt_bad", "pi_test_unknown")).encode()
    resp = await api_client.post(
        "/api/v1/webhooks/stripe",
        content=payload,
        headers={"Stripe-Signature": "t=1,v1=deadbeef"},
    )
    assert resp.status_code == 400


async def test_late_failure_does_not_undo_a_success(
    api_client: AsyncClient, session: AsyncSession
) -> None:
    """A declined card, then a good one: Stripe may deliver the decline last."""
    payment_id, intent_id = await _create_payment(api_client, "wh-late-fail")
    failed = {
        "id": "evt_late_fail",
        "type": "payment_intent.payment_failed",
        "data": {"object": {"id": intent_id}},
    }

    for event in (_succeeded_event("evt_first_ok", intent_id), failed):
        payload, headers = _sign(event)
        resp = await api_client.post("/api/v1/webhooks/stripe", content=payload, headers=headers)
        assert resp.status_code == 200

    fetched = await api_client.get(f"/api/v1/payments/{payment_id}")
    assert fetched.json()["status"] == "succeeded"
    emitted = (
        await session.execute(
            select(OutboxEvent.event_type).where(OutboxEvent.aggregate_id == payment_id)
        )
    ).scalars()
    assert list(emitted) == ["PaymentSucceeded"]  # no PaymentFailed for a paid payment
