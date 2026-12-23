"""Integration tests for ReconciliationService: real Postgres, faked Stripe list."""

import asyncio
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.accounts.constants import DEMO_CUSTOMER_ACCOUNT_ID, DEMO_MERCHANT_ACCOUNT_ID
from app.ledger.service import LedgerService
from app.payments.models import Payment, PaymentStatus
from app.payments.postings import build_capture_postings
from app.payments.stripe_gateway import PaymentIntentSummary
from app.reconciliation.models import BreakKind, ReconciliationBreak
from app.reconciliation.service import ReconciliationService

_DAY = date(2026, 12, 5)
_NOON = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
_NEXT_MIDNIGHT = datetime(2026, 12, 6, 0, 0, tzinfo=UTC)


class _FakeStripe:
    """Returns the intents inside the requested window, like Stripe's list API."""

    def __init__(self, *intents: PaymentIntentSummary) -> None:
        self._intents = intents

    async def list_payment_intents(
        self, *, created_from: datetime, created_to: datetime
    ) -> list[PaymentIntentSummary]:
        return [i for i in self._intents if created_from <= i.created < created_to]


class _BrokenStripe:
    async def list_payment_intents(
        self, *, created_from: datetime, created_to: datetime
    ) -> list[PaymentIntentSummary]:
        raise RuntimeError("stripe is down")


def _intent(intent_id: str, amount: int = 1000, at: datetime = _NOON) -> PaymentIntentSummary:
    return PaymentIntentSummary(intent_id, "succeeded", amount, "USD", at, {})


async def _captured_payment(session: AsyncSession, intent_id: str, at: datetime = _NOON) -> Payment:
    """A succeeded payment with its ledger entries, as the worker would leave it."""
    payment = Payment(
        amount_minor=1000,
        currency="USD",
        customer_account_id=DEMO_CUSTOMER_ACCOUNT_ID,
        status=PaymentStatus.succeeded,
        stripe_payment_intent_id=intent_id,
        created_at=at,
    )
    session.add(payment)
    await session.flush()
    await LedgerService(session).post_transaction(
        build_capture_postings(1000, "USD", DEMO_MERCHANT_ACCOUNT_ID), payment_id=payment.id
    )
    await session.commit()
    return payment


async def _stored(session: AsyncSession) -> list[ReconciliationBreak]:
    return list((await session.execute(select(ReconciliationBreak))).scalars().all())


async def test_matching_day_has_no_breaks(session: AsyncSession) -> None:
    await _captured_payment(session, "pi_ok")

    assert await ReconciliationService(session, _FakeStripe(_intent("pi_ok"))).run(_DAY) == []
    assert await _stored(session) == []


async def test_altered_amount_is_recorded_as_amount_mismatch(session: AsyncSession) -> None:
    payment = await _captured_payment(session, "pi_bad")

    await ReconciliationService(session, _FakeStripe(_intent("pi_bad", amount=900))).run(_DAY)

    [found] = await _stored(session)
    assert found.kind is BreakKind.amount_mismatch
    assert found.payment_id == payment.id
    assert found.run_date == _DAY
    assert found.details["ours"]["amount_minor"] == 1000
    assert found.details["provider"]["amount_minor"] == 900


async def test_rerunning_a_date_replaces_its_breaks(session: AsyncSession) -> None:
    await _captured_payment(session, "pi_bad")
    wrong = _FakeStripe(_intent("pi_bad", amount=900))

    await ReconciliationService(session, wrong).run(_DAY)
    await ReconciliationService(session, wrong).run(_DAY)
    assert len(await _stored(session)) == 1  # not duplicated

    await ReconciliationService(session, _FakeStripe(_intent("pi_bad"))).run(_DAY)
    assert await _stored(session) == []  # fixed, so it is gone


async def test_midnight_split_is_not_a_break(session: AsyncSession) -> None:
    just_before = _NEXT_MIDNIGHT - timedelta(seconds=1)
    just_after = _NEXT_MIDNIGHT + timedelta(seconds=1)
    await _captured_payment(session, "pi_late", at=just_before)
    stripe = _FakeStripe(
        _intent("pi_late", at=just_after),
        _intent("pi_tomorrow", at=just_after),  # belongs to the next day's run
    )

    assert await ReconciliationService(session, stripe).run(_DAY) == []


async def test_payment_saved_after_midnight_is_still_found(session: AsyncSession) -> None:
    """Stripe's intent falls in the day but our row does not."""
    await _captured_payment(session, "pi_early", at=_NEXT_MIDNIGHT + timedelta(seconds=1))
    stripe = _FakeStripe(_intent("pi_early", at=_NEXT_MIDNIGHT - timedelta(seconds=1)))

    assert await ReconciliationService(session, stripe).run(_DAY) == []


async def test_stripe_failure_keeps_the_previous_result(session: AsyncSession) -> None:
    await ReconciliationService(session, _FakeStripe(_intent("pi_unknown"))).run(_DAY)

    with pytest.raises(RuntimeError):
        await ReconciliationService(session, _BrokenStripe()).run(_DAY)

    [found] = await _stored(session)
    assert found.kind is BreakKind.missing_in_ledger


async def test_two_runs_at_once_store_each_break_once(
    session: AsyncSession, db_engine: AsyncEngine
) -> None:
    # A scheduler may start the same run twice. The barrier makes both go on together.
    together = asyncio.Barrier(2)

    class _Overlapping(_FakeStripe):
        async def list_payment_intents(
            self, *, created_from: datetime, created_to: datetime
        ) -> list[PaymentIntentSummary]:
            await together.wait()
            return await super().list_payment_intents(
                created_from=created_from, created_to=created_to
            )

    factory = async_sessionmaker(db_engine, expire_on_commit=False)

    async def run() -> None:
        async with factory() as own:
            await ReconciliationService(own, _Overlapping(_intent("pi_unknown"))).run(_DAY)

    await asyncio.gather(run(), run())

    assert len(await _stored(session)) == 1
