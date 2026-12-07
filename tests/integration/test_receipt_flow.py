"""Integration tests for the notification service's ReceiptService, on real Postgres.

Real Postgres matters here: the idempotency guarantee is the database's unique
constraint plus ON CONFLICT, which an in-memory fake would not exercise.
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.events.schemas import PaymentEvent, PaymentEventType
from notification_service.models import Notification
from notification_service.service import ReceiptService


def _event(event_type: PaymentEventType = PaymentEventType.succeeded) -> PaymentEvent:
    return PaymentEvent(
        event_id=uuid.uuid4(),
        event_type=event_type,
        payment_id=uuid.uuid4(),
        amount_minor=1000,
        currency="USD",
        status="succeeded" if event_type is PaymentEventType.succeeded else "failed",
        occurred_at=datetime.now(tz=UTC),
    )


async def _receipts(session: AsyncSession) -> list[Notification]:
    return list((await session.execute(select(Notification))).scalars().all())


async def test_success_event_sends_one_receipt(session: AsyncSession) -> None:
    event = _event()

    assert await ReceiptService(session).process(event) == "sent"

    [receipt] = await _receipts(session)
    assert receipt.event_id == event.event_id
    assert receipt.payment_id == event.payment_id
    assert receipt.amount_minor == 1000
    assert receipt.currency == "USD"


async def test_replayed_event_sends_nothing_more(session: AsyncSession) -> None:
    event = _event()

    assert await ReceiptService(session).process(event) == "sent"
    assert await ReceiptService(session).process(event) == "duplicate"

    assert len(await _receipts(session)) == 1


async def test_failed_payment_gets_no_receipt(session: AsyncSession) -> None:
    result = await ReceiptService(session).process(_event(PaymentEventType.failed))

    assert result == "ignored"
    assert await _receipts(session) == []
