"""Integration tests for POST /webhooks/stripe (Phase 2), against a real Postgres.

Prove the Phase 2 acceptance: a test payment flows created -> succeeded via a
webhook (which posts the ledger), a duplicate delivery is ignored (no double
post), and a bad signature is rejected. Payloads are signed locally exactly as
Stripe signs them, so signature verification is exercised for real.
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

from app.accounts.constants import (
    CASH_ACCOUNT_ID,
    DEMO_CUSTOMER_ACCOUNT_ID,
    DEMO_MERCHANT_ACCOUNT_ID,
    FEES_ACCOUNT_ID,
)
from app.accounts.models import AccountBalance
from app.ledger.models import LedgerDirection, LedgerEntry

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


async def test_succeeded_webhook_captures_and_posts_ledger(
    api_client: AsyncClient, session: AsyncSession
) -> None:
    payment_id, intent_id = await _create_payment(api_client, "wh-1")

    payload, headers = _sign(_succeeded_event("evt_ok_1", intent_id))
    resp = await api_client.post("/api/v1/webhooks/stripe", content=payload, headers=headers)
    assert resp.status_code == 200

    fetched = await api_client.get(f"/api/v1/payments/{payment_id}")
    assert fetched.json()["status"] == "succeeded"

    entries = (
        (await session.execute(select(LedgerEntry).where(LedgerEntry.payment_id == payment_id)))
        .scalars()
        .all()
    )
    debits = sum(e.amount_minor for e in entries if e.direction is LedgerDirection.debit)
    credits = sum(e.amount_minor for e in entries if e.direction is LedgerDirection.credit)
    assert debits == credits == 1000

    async def balance(account_id: uuid.UUID) -> int:
        row = await session.get(AccountBalance, account_id)
        assert row is not None
        return row.balance_minor

    assert await balance(CASH_ACCOUNT_ID) == 1000
    assert await balance(DEMO_MERCHANT_ACCOUNT_ID) == -971
    assert await balance(FEES_ACCOUNT_ID) == -29


async def test_duplicate_webhook_is_ignored(api_client: AsyncClient, session: AsyncSession) -> None:
    payment_id, intent_id = await _create_payment(api_client, "wh-dup")
    payload, headers = _sign(_succeeded_event("evt_dup", intent_id))

    first = await api_client.post("/api/v1/webhooks/stripe", content=payload, headers=headers)
    second = await api_client.post("/api/v1/webhooks/stripe", content=payload, headers=headers)
    assert first.status_code == second.status_code == 200
    assert first.json()["result"] == "processed"
    assert second.json()["result"] == "duplicate"

    entries = (
        (await session.execute(select(LedgerEntry).where(LedgerEntry.payment_id == payment_id)))
        .scalars()
        .all()
    )
    assert len({e.transaction_id for e in entries}) == 1  # one capture, not doubled
    cash = await session.get(AccountBalance, CASH_ACCOUNT_ID)
    assert cash is not None
    assert cash.balance_minor == 1000  # not 2000


async def test_bad_signature_is_rejected(api_client: AsyncClient) -> None:
    payload = json.dumps(_succeeded_event("evt_bad", "pi_test_unknown")).encode()
    resp = await api_client.post(
        "/api/v1/webhooks/stripe",
        content=payload,
        headers={"Stripe-Signature": "t=1,v1=deadbeef"},
    )
    assert resp.status_code == 400
