"""Integration tests for the payment capture flow, against a real Postgres.

These prove the Phase 1 acceptance criteria end-to-end: a captured payment posts
a balanced double-entry transaction, the account balances move by the
debit-positive convention, and the read endpoints return what was written.
"""

import uuid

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


def _payment_body(amount_minor: int = 1000, currency: str = "USD") -> dict[str, object]:
    return {
        "amount_minor": amount_minor,
        "currency": currency,
        "customer_account_id": str(DEMO_CUSTOMER_ACCOUNT_ID),
    }


async def test_capture_posts_balanced_double_entry(
    api_client: AsyncClient, session: AsyncSession
) -> None:
    resp = await api_client.post(
        "/api/v1/payments", json=_payment_body(1000), headers={"Idempotency-Key": "de-1"}
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["status"] == "succeeded"
    payment_id = uuid.UUID(data["id"])

    entries = (
        (await session.execute(select(LedgerEntry).where(LedgerEntry.payment_id == payment_id)))
        .scalars()
        .all()
    )
    debits = sum(e.amount_minor for e in entries if e.direction is LedgerDirection.debit)
    credits = sum(e.amount_minor for e in entries if e.direction is LedgerDirection.credit)
    assert debits == credits == 1000
    assert len({e.transaction_id for e in entries}) == 1  # all legs share one transaction


async def test_capture_updates_balances_by_convention(
    api_client: AsyncClient, session: AsyncSession
) -> None:
    await api_client.post(
        "/api/v1/payments", json=_payment_body(1000), headers={"Idempotency-Key": "bal-1"}
    )

    async def balance(account_id: uuid.UUID) -> int:
        row = await session.get(AccountBalance, account_id)
        assert row is not None
        return row.balance_minor

    # fee = 1000 * 290 // 10000 = 29; net to merchant = 971
    assert await balance(CASH_ACCOUNT_ID) == 1000  # debit adds
    assert await balance(DEMO_MERCHANT_ACCOUNT_ID) == -971  # credit subtracts
    assert await balance(FEES_ACCOUNT_ID) == -29  # credit subtracts


async def test_balance_endpoint_returns_current_balance(api_client: AsyncClient) -> None:
    await api_client.post(
        "/api/v1/payments", json=_payment_body(1000), headers={"Idempotency-Key": "bal-2"}
    )
    resp = await api_client.get(f"/api/v1/accounts/{CASH_ACCOUNT_ID}/balance")
    assert resp.status_code == 200
    assert resp.json()["balance_minor"] == 1000


async def test_get_payment_roundtrip_and_404(api_client: AsyncClient) -> None:
    created = await api_client.post(
        "/api/v1/payments", json=_payment_body(500), headers={"Idempotency-Key": "get-1"}
    )
    payment_id = created.json()["id"]
    fetched = await api_client.get(f"/api/v1/payments/{payment_id}")
    assert fetched.status_code == 200
    assert fetched.json()["id"] == payment_id

    missing = await api_client.get(f"/api/v1/payments/{uuid.uuid4()}")
    assert missing.status_code == 404
