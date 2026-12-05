"""Integration test for the outbox relay (Phase 3), against a real Postgres.

Uses a fake publisher (records sends, no Kafka broker needed) to prove the relay's
database behaviour: it picks up unpublished rows, hands each to the publisher keyed
by payment id, and stamps published_at so they are never sent again. The real
Kafka round-trip is covered end-to-end later with a Testcontainers broker.
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.events.schemas import TOPIC_PAYMENTS, PaymentEvent, PaymentEventType
from app.outbox.models import OutboxEvent
from app.workers.relay import RelayService


class _FakePublisher:
    """Records what the relay would have sent, instead of touching Kafka."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, bytes, bytes]] = []

    async def send_and_wait(self, topic: str, *, value: bytes, key: bytes) -> object:
        self.sent.append((topic, value, key))
        return None


def _make_outbox_row(payment_id: uuid.UUID) -> OutboxEvent:
    event_id = uuid.uuid4()
    event = PaymentEvent(
        event_id=event_id,
        event_type=PaymentEventType.succeeded,
        payment_id=payment_id,
        amount_minor=1000,
        currency="USD",
        status="succeeded",
        occurred_at=datetime.now(tz=UTC),
    )
    return OutboxEvent(
        id=event_id,
        aggregate_id=payment_id,
        topic=TOPIC_PAYMENTS,
        event_type=PaymentEventType.succeeded.value,
        payload=event.model_dump(mode="json"),
    )


async def test_relay_publishes_and_marks_rows(session: AsyncSession) -> None:
    payment_id = uuid.uuid4()
    session.add(_make_outbox_row(payment_id))
    await session.commit()

    publisher = _FakePublisher()
    published = await RelayService(session, publisher).publish_batch()

    assert published == 1
    assert len(publisher.sent) == 1
    topic, _value, key = publisher.sent[0]
    assert topic == TOPIC_PAYMENTS
    assert key == str(payment_id).encode()  # keyed by payment id for ordering

    # The row is now stamped published, so a second pass sends nothing.
    again = await RelayService(session, publisher).publish_batch()
    assert again == 0
    assert len(publisher.sent) == 1


async def test_relay_skips_already_published(session: AsyncSession) -> None:
    row = _make_outbox_row(uuid.uuid4())
    row.published_at = datetime.now(tz=UTC)
    session.add(row)
    await session.commit()

    publisher = _FakePublisher()
    published = await RelayService(session, publisher).publish_batch()

    assert published == 0
    assert publisher.sent == []
