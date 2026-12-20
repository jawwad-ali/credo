"""The read endpoints behind the operator dashboard, against a real Postgres."""

import uuid
from datetime import UTC, datetime, timedelta

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.accounts.constants import (
    CASH_ACCOUNT_ID,
    DEMO_CUSTOMER_ACCOUNT_ID,
    DEMO_MERCHANT_ACCOUNT_ID,
    FEES_ACCOUNT_ID,
    STRIPE_FEES_ACCOUNT_ID,
)
from app.accounts.service import BalanceService
from app.ledger.posting import Posting
from app.ledger.service import LedgerService
from app.payments.models import Payment, PaymentStatus
from app.payments.postings import build_capture_postings, build_stripe_fee_postings

_NOON = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)


async def _add_payment(
    session: AsyncSession,
    *,
    minutes: int = 0,
    status: PaymentStatus = PaymentStatus.created,
    amount_minor: int = 1500,
) -> Payment:
    payment = Payment(
        amount_minor=amount_minor,
        currency="USD",
        customer_account_id=DEMO_CUSTOMER_ACCOUNT_ID,
        status=status,
        created_at=_NOON + timedelta(minutes=minutes),
    )
    session.add(payment)
    await session.commit()
    return payment


async def _post(session: AsyncSession, postings: list[Posting], payment_id: uuid.UUID) -> None:
    await LedgerService(session).post_transaction(postings, payment_id=payment_id)
    await BalanceService(session).apply_postings(postings)
    await session.commit()


async def _ids(client: AsyncClient, **params: str | int) -> tuple[list[str], str | None]:
    response = await client.get("/api/v1/payments", params=params)
    assert response.status_code == 200, response.text
    body = response.json()
    return [item["id"] for item in body["items"]], body["next_cursor"]


async def test_no_payments_is_an_empty_last_page(api_client: AsyncClient) -> None:
    assert await _ids(api_client) == ([], None)


async def test_pages_are_newest_first_with_no_gaps_or_repeats(
    api_client: AsyncClient, session: AsyncSession
) -> None:
    oldest = await _add_payment(session, minutes=0)
    # Three at the same instant: a page boundary falls inside this tie.
    tied = [await _add_payment(session, minutes=1) for _ in range(3)]
    newest = await _add_payment(session, minutes=2)
    expected = [
        str(newest.id),
        *sorted((str(p.id) for p in tied), reverse=True),
        str(oldest.id),
    ]

    seen: list[str] = []
    cursor: str | None = None
    pages = 0
    while pages == 0 or cursor:
        ids, cursor = await _ids(api_client, limit=2, **({"cursor": cursor} if cursor else {}))
        seen += ids
        pages += 1

    assert seen == expected
    assert pages == 3


async def test_a_full_last_page_has_no_next_cursor(
    api_client: AsyncClient, session: AsyncSession
) -> None:
    for minutes in range(2):
        await _add_payment(session, minutes=minutes)

    ids, cursor = await _ids(api_client, limit=2)

    assert len(ids) == 2
    assert cursor is None


async def test_status_filter(api_client: AsyncClient, session: AsyncSession) -> None:
    failed = await _add_payment(session, status=PaymentStatus.failed)
    await _add_payment(session, minutes=1, status=PaymentStatus.succeeded)

    assert await _ids(api_client, status="failed") == ([str(failed.id)], None)


async def test_bad_query_values_are_rejected(api_client: AsyncClient) -> None:
    for cursor in ("not-a-cursor", "%%%", "aGVsbG8=", "MjAyNi0xMi0wNVQxMjowMDowMHxub3BlCg=="):
        response = await api_client.get("/api/v1/payments", params={"cursor": cursor})
        assert response.status_code == 400, cursor

    for params in ({"limit": 0}, {"limit": 101}, {"status": "nope"}):
        response = await api_client.get("/api/v1/payments", params=params)
        assert response.status_code == 422, params


async def test_the_new_reads_need_the_api_key(api_client: AsyncClient) -> None:
    wrong = {"Authorization": "Bearer wrong"}
    for path in ("/api/v1/payments", f"/api/v1/payments/{uuid.uuid4()}/ledger", "/api/v1/accounts"):
        assert (await api_client.get(path, headers=wrong)).status_code == 401, path


async def test_payment_ledger_shows_the_capture_and_the_stripe_fee(
    api_client: AsyncClient, session: AsyncSession
) -> None:
    payment = await _add_payment(session, status=PaymentStatus.succeeded)
    other = await _add_payment(session, status=PaymentStatus.succeeded)
    await _post(session, build_capture_postings(1500, "USD", DEMO_MERCHANT_ACCOUNT_ID), payment.id)
    await _post(session, build_stripe_fee_postings(74, "USD"), payment.id)
    await _post(session, build_stripe_fee_postings(10, "USD"), other.id)  # must not leak in

    entries = (await api_client.get(f"/api/v1/payments/{payment.id}/ledger")).json()

    assert [(e["account_name"], e["direction"], e["amount_minor"]) for e in entries] == [
        ("System Cash", "debit", 1500),
        ("Demo Merchant", "credit", 1412),
        ("Platform Fees", "credit", 88),
        ("Stripe Processing Fees", "debit", 74),
        ("System Cash", "credit", 74),
    ]
    assert len({e["transaction_id"] for e in entries}) == 2


async def test_payment_ledger_before_capture_and_for_unknown_payment(
    api_client: AsyncClient, session: AsyncSession
) -> None:
    payment = await _add_payment(session)

    assert (await api_client.get(f"/api/v1/payments/{payment.id}/ledger")).json() == []
    missing = await api_client.get(f"/api/v1/payments/{uuid.uuid4()}/ledger")
    assert missing.status_code == 404


async def test_accounts_list_carries_balances_that_sum_to_zero(
    api_client: AsyncClient, session: AsyncSession
) -> None:
    payment = await _add_payment(session, status=PaymentStatus.succeeded)
    await _post(session, build_capture_postings(1500, "USD", DEMO_MERCHANT_ACCOUNT_ID), payment.id)
    await _post(session, build_stripe_fee_postings(74, "USD"), payment.id)

    accounts = (await api_client.get("/api/v1/accounts")).json()

    balances = {uuid.UUID(a["id"]): a["balance_minor"] for a in accounts}
    assert balances[CASH_ACCOUNT_ID] == 1426
    assert balances[STRIPE_FEES_ACCOUNT_ID] == 74
    assert balances[DEMO_MERCHANT_ACCOUNT_ID] == -1412
    assert balances[FEES_ACCOUNT_ID] == -88
    assert sum(balances.values()) == 0
    assert len(accounts) == 6  # four system accounts and the two demo ones
