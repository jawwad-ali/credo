"""LedgerProjector — writes the ledger from payment events, exactly once.

This is the work that used to live in the webhook: on a PaymentSucceeded event it
posts the double-entry capture (cash in, merchant + fees out) and updates balances.
A refund event posts the money going back, and a failed refund posts it returning.
It is driven by the Kafka ledger-worker, but kept as a plain service so it can be
tested without a broker.

Idempotency: before acting it checks the processed_events log for (its group, the
event id). If seen, it does nothing; otherwise it posts the ledger AND records the
event in the SAME transaction, so a replayed event never double-posts.
"""

from sqlalchemy.ext.asyncio import AsyncSession

from app.accounts.constants import DEMO_MERCHANT_ACCOUNT_ID
from app.accounts.service import BalanceService
from app.consumers.models import ProcessedEvent
from app.events.schemas import PaymentEvent, PaymentEventType
from app.ledger.service import LedgerService

# Not used by name: ledger_entries has a foreign key to payments, so the Payment
# model must be loaded or the worker process fails on its first ledger write.
from app.payments import models as _payments_models  # noqa: F401
from app.payments.postings import (
    build_capture_postings,
    build_refund_postings,
    build_refund_reversal_postings,
)

LEDGER_CONSUMER_GROUP = "ledger-worker"

# The events that move money, and the legs each one posts.
_POSTINGS_FOR = {
    PaymentEventType.succeeded: build_capture_postings,
    PaymentEventType.refunded: build_refund_postings,
    PaymentEventType.refund_failed: build_refund_reversal_postings,
}


class LedgerProjector:
    """Applies payment events to the ledger, idempotently."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._ledger = LedgerService(session)
        self._balances = BalanceService(session)

    async def process(self, event: PaymentEvent) -> str:
        """Post the ledger for this event once; return a short status."""
        seen = await self._session.get(ProcessedEvent, (LEDGER_CONSUMER_GROUP, event.event_id))
        if seen is not None:
            return "duplicate"  # already handled -> do nothing

        if event.event_type in _POSTINGS_FOR:
            await self._post(event)

        # Record the event in the same tx as the ledger write: both commit or
        # neither does, so we can never post without recording (or vice versa).
        self._session.add(
            ProcessedEvent(consumer_group=LEDGER_CONSUMER_GROUP, event_id=event.event_id)
        )
        await self._session.commit()
        return "processed"

    async def _post(self, event: PaymentEvent) -> None:
        build = _POSTINGS_FOR[event.event_type]
        postings = build(event.amount_minor, event.currency, DEMO_MERCHANT_ACCOUNT_ID)
        await self._ledger.post_transaction(postings, payment_id=event.payment_id)
        await self._balances.apply_postings(postings)
