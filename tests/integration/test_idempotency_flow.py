"""Integration tests for idempotent POST /payments, against a real Postgres.

These prove a retried request is not processed twice, a reused key with a
different body is rejected, and the endpoint's auth / required-header rules hold.
"""

from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.accounts.constants import CASH_ACCOUNT_ID, DEMO_CUSTOMER_ACCOUNT_ID
from app.accounts.models import AccountBalance
from app.payments.models import Payment


def _payment_body(amount_minor: int = 1000) -> dict[str, object]:
    return {
        "amount_minor": amount_minor,
        "currency": "USD",
        "customer_account_id": str(DEMO_CUSTOMER_ACCOUNT_ID),
    }


async def test_same_key_replays_and_does_not_double_charge(
    api_client: AsyncClient, session: AsyncSession
) -> None:
    headers = {"Idempotency-Key": "replay-key"}
    first = await api_client.post("/api/v1/payments", json=_payment_body(1000), headers=headers)
    second = await api_client.post("/api/v1/payments", json=_payment_body(1000), headers=headers)

    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["id"] == second.json()["id"]  # replayed, not reprocessed

    count = (await session.execute(select(func.count()).select_from(Payment))).scalar_one()
    assert count == 1  # only one payment row created
    cash = await session.get(AccountBalance, CASH_ACCOUNT_ID)
    assert cash is not None
    assert cash.balance_minor == 1000  # charged once, not twice


async def test_same_key_different_body_is_conflict(api_client: AsyncClient) -> None:
    headers = {"Idempotency-Key": "conflict-key"}
    first = await api_client.post("/api/v1/payments", json=_payment_body(1000), headers=headers)
    second = await api_client.post("/api/v1/payments", json=_payment_body(2000), headers=headers)
    assert first.status_code == 201
    assert second.status_code == 409  # same key, different request


async def test_missing_idempotency_key_is_rejected(api_client: AsyncClient) -> None:
    resp = await api_client.post("/api/v1/payments", json=_payment_body())
    assert resp.status_code == 400


async def test_invalid_api_key_is_unauthorized(api_client: AsyncClient) -> None:
    resp = await api_client.post(
        "/api/v1/payments",
        json=_payment_body(),
        headers={"Authorization": "Bearer wrong", "Idempotency-Key": "x"},
    )
    assert resp.status_code == 401
