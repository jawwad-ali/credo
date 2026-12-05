"""Integration test for the ledger projector (Phase 3), against a real Postgres.

Drives LedgerProjector directly (no Kafka broker) to prove the two things that
matter: a PaymentSucceeded event posts a balanced capture and updates balances,
and REPLAYING the same event posts nothing more (exactly-once effect over
at-least-once delivery). The real Kafka round-trip is covered end-to-end next.
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.accounts.constants import (
    CASH_ACCOUNT_ID,
    DEMO_CUSTOMER_ACCOUNT_ID,
    DEMO_MERCHANT_ACCOUNT_ID,
    FEES_ACCOUNT_ID,
)
from app.accounts.models import AccountBalance
from app.consumers.ledger_projector import LEDGER_CONSUMER_GROUP, LedgerProjector
from app.consumers.models import ProcessedEvent
from app.events.schemas import PaymentEvent, PaymentEventType
from app.ledger.models import LedgerDirection, LedgerEntry
from app.payments.models import Payment, PaymentStatus


async def _succeeded_event(payment_id: uuid.UUID) -> PaymentEvent:
    return PaymentEvent(
        event_id=uuid.uuid4(),
        event_type=PaymentEventType.succeeded,
        payment_id=payment_id,
        amount_minor=1000,
        currency="USD",
        status="succeeded",
        occurred_at=datetime.now(tz=UTC),
    )


async def _balance(session: AsyncSession, account_id: uuid.UUID) -> int:
    row = await session.get(AccountBalance, account_id)
    assert row is not None
    return row.balance_minor


async def test_consumer_posts_ledger_once_and_dedupes(session: AsyncSession) -> None:
    # The payment already exists and is succeeded (the webhook did that earlier).
    payment = Payment(
        amount_minor=1000,
        currency="USD",
        customer_account_id=DEMO_CUSTOMER_ACCOUNT_ID,
        status=PaymentStatus.succeeded,
    )
    session.add(payment)
    await session.commit()

    event = await _succeeded_event(payment.id)

    assert await LedgerProjector(session).process(event) == "processed"

    entries = (
        (await session.execute(select(LedgerEntry).where(LedgerEntry.payment_id == payment.id)))
        .scalars()
        .all()
    )
    debits = sum(e.amount_minor for e in entries if e.direction is LedgerDirection.debit)
    credits = sum(e.amount_minor for e in entries if e.direction is LedgerDirection.credit)
    assert debits == credits == 1000

    assert await _balance(session, CASH_ACCOUNT_ID) == 1000
    assert await _balance(session, DEMO_MERCHANT_ACCOUNT_ID) == -971
    assert await _balance(session, FEES_ACCOUNT_ID) == -29

    # The event is recorded as processed...
    assert (await session.get(ProcessedEvent, (LEDGER_CONSUMER_GROUP, event.event_id))) is not None

    # ...so replaying it does nothing — no double post, balances unchanged.
    assert await LedgerProjector(session).process(event) == "duplicate"
    entries_after = (
        (await session.execute(select(LedgerEntry).where(LedgerEntry.payment_id == payment.id)))
        .scalars()
        .all()
    )
    assert len(entries_after) == len(entries)
    assert await _balance(session, CASH_ACCOUNT_ID) == 1000
