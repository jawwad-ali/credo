"""OutboxService — writes event rows into the outbox in the caller's transaction.

Callers insert an event here in the SAME transaction as the state change it
describes. Nothing is published from here; the relay does that later. Keeping
this write transactional is the whole point of the outbox pattern — the state
change and its event commit together or not at all, so an event is never lost
and never fabricated for a change that rolled back.
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.events.schemas import TOPIC_PAYMENTS, PaymentEvent, PaymentEventType
from app.outbox.models import OutboxEvent
from app.payments.models import Payment


class OutboxService:
    """Records payment events into the outbox table."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def record_payment_event(
        self,
        payment: Payment,
        event_type: PaymentEventType,
        *,
        amount_minor: int | None = None,
        refund_id: uuid.UUID | None = None,
    ) -> OutboxEvent:
        """Insert an event describing the payment's current state.

        The outbox row's id is reused as the event id in the payload, so one row
        is exactly one event and consumers can dedupe on that single identity.
        """
        event_id = uuid.uuid4()
        event = PaymentEvent(
            event_id=event_id,
            event_type=event_type,
            payment_id=payment.id,
            amount_minor=payment.amount_minor if amount_minor is None else amount_minor,
            refund_id=refund_id,
            currency=payment.currency,
            status=payment.status.value,
            occurred_at=datetime.now(tz=UTC),
        )
        row = OutboxEvent(
            id=event_id,
            aggregate_id=payment.id,
            topic=TOPIC_PAYMENTS,
            event_type=event_type.value,
            payload=event.model_dump(mode="json"),
        )
        self._session.add(row)
        await self._session.flush()
        return row
