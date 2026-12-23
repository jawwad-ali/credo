"""Webhook processing: turn a verified Stripe event into a state change + an event.

Runs inside the caller's DB transaction, so the dedupe record, the payment
status change, and the outbox event all commit together (atomic). Dedupe is by
Stripe event id (the ``webhook_events`` primary key): a repeat delivery is
recognised and skipped, so an event is written to the outbox at most once.

From Phase 3 the webhook no longer posts the ledger itself. On success it records
the new status and writes a PaymentSucceeded row to the outbox; the relay then
publishes it and an idempotent ledger-worker posts the ledger from that event.
This keeps the money-moving work off the request path and reliable across crashes.
"""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.events.schemas import PaymentEventType
from app.outbox.service import OutboxService
from app.payments.models import Payment, PaymentStatus
from app.payments.refunds import RefundService
from app.webhooks.models import WebhookEvent

_SUCCEEDED = "payment_intent.succeeded"
_FAILED = "payment_intent.payment_failed"
# Each carries a Refund object. Which of them an account sends depends on its API version.
_REFUND_EVENTS = frozenset(
    {"refund.created", "refund.updated", "refund.failed", "charge.refund.updated"}
)
# A payment can only succeed from here. A late copy of the success event must not
# pull a refunded payment back to "succeeded" and post its money a second time.
_CAN_SUCCEED = (
    PaymentStatus.created,
    PaymentStatus.authorized,
    PaymentStatus.captured,
    PaymentStatus.failed,
)


class WebhookService:
    """Applies a verified Stripe event to payment state and emits a domain event."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._outbox = OutboxService(session)

    async def process(self, event: dict[str, Any]) -> str:
        """Record the event (dedupe) and apply its effect; return a short status."""
        event_id = str(event["id"])
        if await self._session.get(WebhookEvent, event_id) is not None:
            return "duplicate"  # already seen -> do nothing (idempotent)

        record = WebhookEvent(id=event_id, type=str(event["type"]), payload=event)
        self._session.add(record)
        await self._session.flush()

        if event["type"] == _SUCCEEDED:
            await self._mark_succeeded(event)
        elif event["type"] == _FAILED:
            await self._mark_failed(event)
        elif event["type"] in _REFUND_EVENTS:
            await RefundService(self._session).apply_provider_update(event["data"]["object"])
        # other event types are recorded for the log but need no action

        record.processed_at = datetime.now(tz=UTC)
        await self._session.flush()
        return "processed"

    async def _find_payment(self, event: dict[str, Any]) -> Payment | None:
        intent_id = str(event["data"]["object"]["id"])
        stmt = select(Payment).where(Payment.stripe_payment_intent_id == intent_id)
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def _mark_succeeded(self, event: dict[str, Any]) -> None:
        payment = await self._find_payment(event)
        if payment is None or payment.status not in _CAN_SUCCEED:
            return  # unknown PaymentIntent, or already handled -> nothing to do
        payment.status = PaymentStatus.succeeded
        # Emit the event in THIS transaction; the ledger is posted later by the
        # consumer that reads it. Status change + event commit together.
        await self._outbox.record_payment_event(payment, PaymentEventType.succeeded)
        await self._session.flush()

    async def _mark_failed(self, event: dict[str, Any]) -> None:
        payment = await self._find_payment(event)
        # Only a payment still waiting can fail. Stripe does not deliver events in order,
        # so a declined first try can arrive after the retry that succeeded.
        waiting = (PaymentStatus.created, PaymentStatus.authorized)
        if payment is None or payment.status not in waiting:
            return
        payment.status = PaymentStatus.failed
        await self._outbox.record_payment_event(payment, PaymentEventType.failed)
        await self._session.flush()
