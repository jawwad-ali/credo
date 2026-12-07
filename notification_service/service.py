"""ReceiptService — "sends" one receipt per successful payment event.

Kept as a plain service (no Kafka in here) so it can be tested without a broker;
the worker feeds it events.

Idempotency: the insert uses ON CONFLICT DO NOTHING on the unique ``event_id``, so
the database decides in one atomic step whether this event already has a receipt.
That also holds when two copies of the service handle the same event at once,
which a "check first, then insert" approach would not handle gracefully.

Limit worth knowing: this is exactly-once only because "sending" IS the row. With
a real email provider, the send and the database commit cannot be one atomic step;
we would also pass ``event_id`` to the provider as its idempotency key.
"""

import logging
import uuid

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.events.schemas import PaymentEvent, PaymentEventType
from notification_service.models import Notification

logger = logging.getLogger(__name__)

_CHANNEL_EMAIL = "email"


def _fake_recipient(payment_id: uuid.UUID) -> str:
    # The MVP stores no customer email, and the event carries none. ".test" is a
    # reserved domain, so this address can never reach a real inbox.
    return f"receipt+{payment_id}@example.test"


class ReceiptService:
    """Turns payment events into receipts, at most one per event."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def process(self, event: PaymentEvent) -> str:
        """Return "sent", "duplicate" (already sent) or "ignored" (not a success)."""
        if event.event_type is not PaymentEventType.succeeded:
            return "ignored"

        stmt = (
            insert(Notification)
            .values(
                id=uuid.uuid4(),
                event_id=event.event_id,
                payment_id=event.payment_id,
                channel=_CHANNEL_EMAIL,
                recipient=_fake_recipient(event.payment_id),
                amount_minor=event.amount_minor,
                currency=event.currency,
            )
            .on_conflict_do_nothing(index_elements=[Notification.event_id])
            .returning(Notification.id)
        )
        # RETURNING yields no row when the conflict skipped the insert.
        inserted_id = (await self._session.execute(stmt)).scalar_one_or_none()
        await self._session.commit()
        if inserted_id is None:
            return "duplicate"

        # Ids only (no recipient): logs must not carry personal data.
        logger.info(
            "receipt sent",
            extra={"payment_id": str(event.payment_id), "event_id": str(event.event_id)},
        )
        return "sent"
