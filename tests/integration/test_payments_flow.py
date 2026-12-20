"""Integration tests for POST /payments (Phase 2), against a real Postgres.

Creating a payment opens a Stripe PaymentIntent (faked, no network) and returns
status ``created`` + a client_secret. No money moves yet: the ledger stays empty
and balances stay zero until Stripe confirms success via webhook (tested in
test_webhook_flow.py).
"""

import uuid

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.accounts.constants import CASH_ACCOUNT_ID, DEMO_CUSTOMER_ACCOUNT_ID
from app.accounts.models import AccountBalance
from app.ledger.models import LedgerEntry
from app.payments.models import Payment


def _payment_body(amount_minor: int = 1000, currency: str = "USD") -> dict[str, object]:
    return {
        "amount_minor": amount_minor,
        "currency": currency,
        "customer_account_id": str(DEMO_CUSTOMER_ACCOUNT_ID),
    }


async def test_create_payment_opens_intent_in_created_state(api_client: AsyncClient) -> None:
    resp = await api_client.post(
        "/api/v1/payments", json=_payment_body(1000), headers={"Idempotency-Key": "pi-1"}
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["status"] == "created"
    assert data["stripe_payment_intent_id"]  # a PaymentIntent was opened
    assert data["client_secret"]  # returned so a client could confirm the card


async def test_create_payment_posts_no_ledger_yet(
    api_client: AsyncClient, session: AsyncSession
) -> None:
    resp = await api_client.post(
        "/api/v1/payments", json=_payment_body(1000), headers={"Idempotency-Key": "pi-2"}
    )
    payment_id = uuid.UUID(resp.json()["id"])

    entries = (
        (await session.execute(select(LedgerEntry).where(LedgerEntry.payment_id == payment_id)))
        .scalars()
        .all()
    )
    assert entries == []  # no ledger entries until the webhook confirms success
    cash = await session.get(AccountBalance, CASH_ACCOUNT_ID)
    assert cash is not None
    assert cash.balance_minor == 0  # money has not moved yet


async def test_balance_endpoint_returns_zero_before_any_capture(api_client: AsyncClient) -> None:
    resp = await api_client.get(f"/api/v1/accounts/{CASH_ACCOUNT_ID}/balance")
    assert resp.status_code == 200
    assert resp.json()["balance_minor"] == 0


async def test_get_payment_roundtrip_and_404(api_client: AsyncClient) -> None:
    created = await api_client.post(
        "/api/v1/payments", json=_payment_body(500), headers={"Idempotency-Key": "get-1"}
    )
    payment_id = created.json()["id"]
    fetched = await api_client.get(f"/api/v1/payments/{payment_id}")
    assert fetched.status_code == 200
    assert fetched.json()["id"] == payment_id
    assert fetched.json()["status"] == "created"

    missing = await api_client.get(f"/api/v1/payments/{uuid.uuid4()}")
    assert missing.status_code == 404


async def test_only_the_ledger_currency_is_accepted(
    api_client: AsyncClient, session: AsyncSession
) -> None:
    """A EUR capture would be added into the USD balances as if it were dollars."""
    headers = {"Idempotency-Key": "currency-1"}

    refused = await api_client.post(
        "/api/v1/payments", json=_payment_body(1000, "EUR"), headers=headers
    )

    assert refused.status_code == 422
    assert "only USD is accepted" in refused.text
    assert (await session.execute(select(Payment))).scalars().all() == []
    # A refused request does not use up its key: the corrected one goes through.
    accepted = await api_client.post("/api/v1/payments", json=_payment_body(1000), headers=headers)
    assert accepted.status_code == 201
