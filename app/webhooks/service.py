"""Webhook processing: turn a verified Stripe event into state + ledger changes.

Runs inside the caller's DB transaction, so the dedupe record, the payment
status change, and the ledger entries all commit together (atomic). Dedupe is by
Stripe event id (the ``webhook_events`` primary key): a repeat delivery is
recognised and skipped, so the ledger is never posted twice for one event.

This is where the money actually moves — only when Stripe confirms success,
never from the API response.
"""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.accounts.constants import DEMO_MERCHANT_ACCOUNT_ID
from app.accounts.service import BalanceService
from app.ledger.service import LedgerService
from app.payments.models import Payment, PaymentStatus
from app.payments.postings import build_capture_postings
from app.webhooks.models import WebhookEvent

_SUCCEEDED = "payment_intent.succeeded"
_FAILED = "payment_intent.payment_failed"


class WebhookService:
    """Applies a verified Stripe event to payment state and the ledger."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._ledger = LedgerService(session)
        self._balances = BalanceService(session)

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
        if payment is None or payment.status == PaymentStatus.succeeded:
            return  # unknown PaymentIntent, or already captured -> nothing to do
        postings = build_capture_postings(
            payment.amount_minor, payment.currency, DEMO_MERCHANT_ACCOUNT_ID
        )
        await self._ledger.post_transaction(postings, payment_id=payment.id)
        await self._balances.apply_postings(postings)
        payment.status = PaymentStatus.succeeded
        await self._session.flush()

    async def _mark_failed(self, event: dict[str, Any]) -> None:
        payment = await self._find_payment(event)
        if payment is None:
            return
        payment.status = PaymentStatus.failed
        await self._session.flush()
