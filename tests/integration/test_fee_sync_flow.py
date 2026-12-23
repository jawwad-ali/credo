"""Stripe fee booking against a real Postgres, with a faked Stripe lookup.

A $15.00 payment with a 74-cent fee mirrors what Stripe test mode really does.
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.accounts.constants import (
    CASH_ACCOUNT_ID,
    DEMO_CUSTOMER_ACCOUNT_ID,
    DEMO_MERCHANT_ACCOUNT_ID,
    FEES_ACCOUNT_ID,
    STRIPE_FEES_ACCOUNT_ID,
)
from app.accounts.models import AccountBalance
from app.accounts.service import BalanceService
from app.ledger.models import LedgerDirection, LedgerEntry
from app.ledger.service import LedgerService
from app.payments.fee_sync import FeeSync
from app.payments.models import Payment, PaymentStatus, StripeFee
from app.payments.postings import build_capture_postings
from app.payments.stripe_gateway import (
    PaymentFee,
    PaymentIntentSummary,
    PaymentProviderError,
)
from app.reconciliation.service import ReconciliationService


class _FakeFees:
    """Answers from a dict: a fee, None (not ready yet) or an error to raise."""

    def __init__(self, answers: dict[str, PaymentFee | Exception | None]) -> None:
        self.answers = answers
        self.asked: list[str] = []

    async def get_payment_fee(self, intent_id: str) -> PaymentFee | None:
        self.asked.append(intent_id)
        answer = self.answers[intent_id]
        if isinstance(answer, Exception):
            raise answer
        return answer


def _fee(intent_id: str, amount: int = 74, currency: str = "USD") -> PaymentFee:
    return PaymentFee(f"txn_{intent_id}", amount, currency)


async def _payment(
    session: AsyncSession,
    intent_id: str,
    *,
    captured: bool = True,
    currency: str = "USD",
    created_at: datetime | None = None,
) -> Payment:
    """A succeeded payment, by default with the capture the ledger worker posts."""
    payment = Payment(
        amount_minor=1500,
        currency=currency,
        customer_account_id=DEMO_CUSTOMER_ACCOUNT_ID,
        status=PaymentStatus.succeeded,
        stripe_payment_intent_id=intent_id,
        created_at=created_at or datetime.now(tz=UTC),
    )
    session.add(payment)
    await session.flush()
    if captured:
        postings = build_capture_postings(1500, currency, DEMO_MERCHANT_ACCOUNT_ID)
        await LedgerService(session).post_transaction(postings, payment_id=payment.id)
        await BalanceService(session).apply_postings(postings)
    await session.commit()
    return payment


def _sync(engine: AsyncEngine, provider: _FakeFees, **options: int) -> FeeSync:
    return FeeSync(async_sessionmaker(engine, expire_on_commit=False), provider, **options)


async def _balance(session: AsyncSession, account_id: object) -> int:
    row = await session.get(AccountBalance, account_id, populate_existing=True)
    assert row is not None
    return row.balance_minor


async def _fee_rows(session: AsyncSession) -> list[StripeFee]:
    return list((await session.execute(select(StripeFee))).scalars().all())


async def test_fee_is_booked_once_it_is_ready_and_only_once(
    session: AsyncSession, db_engine: AsyncEngine
) -> None:
    payment = await _payment(session, "pi_1")
    provider = _FakeFees({"pi_1": None})  # Stripe has not worked it out yet

    assert await _sync(db_engine, provider).run_once() == 0
    assert await _fee_rows(session) == []

    provider.answers["pi_1"] = _fee("pi_1")
    assert await _sync(db_engine, provider).run_once() == 1

    # CASH now equals what Stripe pays out: 1500 - 74.
    assert await _balance(session, CASH_ACCOUNT_ID) == 1426
    assert await _balance(session, STRIPE_FEES_ACCOUNT_ID) == 74
    assert await _balance(session, DEMO_MERCHANT_ACCOUNT_ID) == -1412
    assert await _balance(session, FEES_ACCOUNT_ID) == -88
    [row] = await _fee_rows(session)
    assert (row.payment_id, row.fee_minor, row.balance_transaction_id) == (
        payment.id,
        74,
        "txn_pi_1",
    )
    assert row.transaction_id is not None

    # A later pass does not even ask again, and books nothing more.
    provider.asked.clear()
    assert await _sync(db_engine, provider).run_once() == 0
    assert provider.asked == []
    assert await _balance(session, CASH_ACCOUNT_ID) == 1426


async def test_recording_the_same_fee_twice_books_it_once(
    session: AsyncSession, db_engine: AsyncEngine
) -> None:
    """Two instances can both pick up a payment before either has saved its fee."""
    payment = await _payment(session, "pi_1")
    sync = _sync(db_engine, _FakeFees({}))

    assert await sync._record(payment, _fee("pi_1")) is True
    assert await sync._record(payment, _fee("pi_1")) is False

    assert await _balance(session, STRIPE_FEES_ACCOUNT_ID) == 74
    assert len(await _fee_rows(session)) == 1


async def test_every_transaction_still_balances(
    session: AsyncSession, db_engine: AsyncEngine
) -> None:
    await _payment(session, "pi_1")
    await _sync(db_engine, _FakeFees({"pi_1": _fee("pi_1")})).run_once()

    signed = func.sum(LedgerEntry.amount_minor).filter(
        LedgerEntry.direction == LedgerDirection.debit
    ) - func.sum(LedgerEntry.amount_minor).filter(LedgerEntry.direction == LedgerDirection.credit)
    totals = (
        (await session.execute(select(signed).group_by(LedgerEntry.transaction_id))).scalars().all()
    )

    assert len(totals) == 2  # the capture and the fee
    assert all(total == 0 for total in totals)


async def test_payment_without_a_capture_is_left_for_later(
    session: AsyncSession, db_engine: AsyncEngine
) -> None:
    await _payment(session, "pi_1", captured=False)
    provider = _FakeFees({"pi_1": _fee("pi_1")})

    assert await _sync(db_engine, provider).run_once() == 0
    assert provider.asked == []


async def test_old_payments_are_no_longer_asked_about(
    session: AsyncSession, db_engine: AsyncEngine
) -> None:
    await _payment(session, "pi_old", created_at=datetime.now(tz=UTC) - timedelta(days=8))
    provider = _FakeFees({})

    assert await _sync(db_engine, provider).run_once() == 0
    assert provider.asked == []


async def test_fee_in_another_currency_is_saved_but_not_booked(
    session: AsyncSession, db_engine: AsyncEngine
) -> None:
    await _payment(session, "pi_eur", currency="EUR")
    provider = _FakeFees({"pi_eur": _fee("pi_eur", currency="USD")})

    assert await _sync(db_engine, provider).run_once() == 1

    assert await _balance(session, STRIPE_FEES_ACCOUNT_ID) == 0
    [row] = await _fee_rows(session)
    assert (row.currency, row.transaction_id) == ("USD", None)


async def test_zero_fee_is_saved_without_ledger_entries(
    session: AsyncSession, db_engine: AsyncEngine
) -> None:
    await _payment(session, "pi_free")

    assert await _sync(db_engine, _FakeFees({"pi_free": _fee("pi_free", 0)})).run_once() == 1

    [row] = await _fee_rows(session)
    assert (row.fee_minor, row.transaction_id) == (0, None)


async def test_failing_payments_do_not_block_newer_ones(
    session: AsyncSession, db_engine: AsyncEngine
) -> None:
    """One per page, oldest first: the failures must not hide the good payment."""
    start = datetime.now(tz=UTC) - timedelta(minutes=10)
    for number, intent_id in enumerate(["pi_bad", "pi_wait", "pi_good"]):
        await _payment(session, intent_id, created_at=start + timedelta(minutes=number))
    provider = _FakeFees(
        {
            "pi_bad": PaymentProviderError("No such payment_intent"),
            "pi_wait": None,
            "pi_good": _fee("pi_good"),
        }
    )

    assert await _sync(db_engine, provider, page_size=1).run_once() == 1
    assert provider.asked == ["pi_bad", "pi_wait", "pi_good"]


async def test_pass_stops_when_stripe_keeps_failing(
    session: AsyncSession, db_engine: AsyncEngine
) -> None:
    start = datetime.now(tz=UTC) - timedelta(minutes=10)
    for number in range(8):
        await _payment(session, f"pi_{number}", created_at=start + timedelta(seconds=number))
    provider = _FakeFees({f"pi_{n}": PaymentProviderError("down") for n in range(8)})

    assert await _sync(db_engine, provider).run_once() == 0
    assert len(provider.asked) == 5


class _FakeStripeList:
    def __init__(self, intent: PaymentIntentSummary) -> None:
        self._intent = intent

    async def list_payment_intents(
        self, *, created_from: datetime, created_to: datetime
    ) -> list[PaymentIntentSummary]:
        return [self._intent]


async def test_reconciliation_is_not_confused_by_the_fee_entries(
    session: AsyncSession, db_engine: AsyncEngine
) -> None:
    """The fee adds a second debit; it must not count towards what was received."""
    now = datetime.now(tz=UTC)
    await _payment(session, "pi_1", created_at=now)
    await _sync(db_engine, _FakeFees({"pi_1": _fee("pi_1")})).run_once()
    stripe = _FakeStripeList(PaymentIntentSummary("pi_1", "succeeded", 1500, "USD", now, {}))

    assert await ReconciliationService(session, stripe).run(now.date()) == []


async def test_a_payment_refunded_before_its_fee_arrived_still_gets_it(
    session: AsyncSession, db_engine: AsyncEngine
) -> None:
    payment = await _payment(session, "pi_refunded")
    payment.status = PaymentStatus.refunded
    await session.commit()

    assert await _sync(db_engine, _FakeFees({"pi_refunded": _fee("pi_refunded")})).run_once() == 1
