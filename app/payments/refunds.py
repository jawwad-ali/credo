"""Refunds: hold the money, then apply what Stripe says happened to it.

As with payments, Stripe is the only authority. A refund stays ``pending`` until a
webhook reports on it, and the ledger is written from the event that change puts in
the outbox. The platform fee is not returned: a refund comes wholly out of the
merchant's balance.

Every change to a payment's refunds is made while holding a lock on the payment row,
so two requests (or two webhooks) cannot both act on the same money.
"""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.events.schemas import PaymentEventType
from app.outbox.service import OutboxService
from app.payments.exceptions import (
    PaymentNotFoundError,
    PaymentNotRefundableError,
    RefundBeforePaymentError,
    RefundTooLargeError,
)
from app.payments.models import (
    MONEY_RECEIVED_STATUSES,
    Payment,
    PaymentStatus,
    Refund,
    RefundStatus,
)

_REFUND_ID_NAMESPACE = uuid.UUID("b2a4d0f1-7c35-4a8e-9a61-3f0c8d2e5b77")
_CAN_BE_REFUNDED = (PaymentStatus.succeeded, PaymentStatus.partially_refunded)
# Stripe's refund statuses that settle the matter. "pending" and "requires_action" do not.
_PROVIDER_STATUS = {
    "succeeded": RefundStatus.succeeded,
    "failed": RefundStatus.failed,
    "canceled": RefundStatus.failed,
}


def refund_id_for(idempotency_key: str) -> uuid.UUID:
    """The refund id for a request: the same key always gives the same id."""
    return uuid.uuid5(_REFUND_ID_NAMESPACE, idempotency_key)


class RefundService:
    """Works inside the caller's transaction; the caller commits."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._outbox = OutboxService(session)

    async def reserve(
        self, *, refund_id: uuid.UUID, payment_id: uuid.UUID, amount_minor: int | None
    ) -> tuple[Payment, Refund]:
        """Record a pending refund, if that much is still there to give back.

        ``amount_minor`` None means everything that is left. Committing releases the
        lock; from then on the pending row holds the money.
        """
        payment = await self._lock_payment(Payment.id == payment_id)
        if payment is None:
            raise PaymentNotFoundError(payment_id)
        if payment.status not in _CAN_BE_REFUNDED:
            raise PaymentNotRefundableError(payment.status)

        held = await self._total(payment.id, RefundStatus.pending, RefundStatus.succeeded)
        left = payment.amount_minor - held
        amount = left if amount_minor is None else amount_minor
        if left <= 0 or amount > left:
            raise RefundTooLargeError(max(left, 0), payment.currency)

        refund = _new_refund(refund_id, payment, amount, payment.currency)
        self._session.add(refund)
        await self._session.flush()
        return payment, refund

    async def reject(self, refund: Refund, reason: str) -> None:
        """Stripe refused the request, so the money it held is free again."""
        refund.status = RefundStatus.failed
        refund.failure_reason = reason[:255]
        await self._session.flush()

    async def apply_provider_update(self, data: dict[str, Any]) -> None:
        """Bring our records in line with one Stripe Refund object from a webhook."""
        intent_id = data.get("payment_intent")
        if not intent_id:
            return
        payment = await self._lock_payment(Payment.stripe_payment_intent_id == str(intent_id))
        if payment is None:
            return  # not a payment of ours

        refund = await self._find(payment, data) or self._adopt(payment, data)
        refund.stripe_refund_id = str(data["id"])

        status = _PROVIDER_STATUS.get(str(data.get("status")))
        # Stripe does not keep events in order: failed is final, and news that
        # changes nothing is ignored.
        if status is None or refund.status in (status, RefundStatus.failed):
            await self._session.flush()
            return

        money_had_gone_back = refund.status is RefundStatus.succeeded
        refund.status = status
        if status is RefundStatus.succeeded:
            event_type = PaymentEventType.refunded
        else:
            refund.failure_reason = str(data.get("failure_reason") or data.get("status"))[:255]
            if not money_had_gone_back:
                await self._session.flush()
                return  # nothing moved, so there is nothing to post or undo
            event_type = PaymentEventType.refund_failed

        await self._session.flush()
        await self._set_payment_status(payment)
        await self._outbox.record_payment_event(
            payment, event_type, amount_minor=refund.amount_minor, refund_id=refund.id
        )

    async def _find(self, payment: Payment, data: dict[str, Any]) -> Refund | None:
        """Our row for this Stripe refund: by its id, or by the id we sent with it.

        The second matters when the webhook arrives before the API has stored
        Stripe's answer, or when that answer never came.
        """
        stmt = select(Refund).where(
            Refund.payment_id == payment.id, Refund.stripe_refund_id == str(data["id"])
        )
        refund = (await self._session.execute(stmt)).scalar_one_or_none()
        if refund is not None:
            return refund
        try:
            ours = uuid.UUID((data.get("metadata") or {}).get("refund_id", ""))
        except ValueError:
            return None
        stmt = select(Refund).where(Refund.payment_id == payment.id, Refund.id == ours)
        return (await self._session.execute(stmt)).scalar_one_or_none()

    def _adopt(self, payment: Payment, data: dict[str, Any]) -> Refund:
        """Record a refund made outside this API, for example in the Stripe dashboard."""
        if payment.status not in MONEY_RECEIVED_STATUSES:
            # The success webhook is late. Failing this delivery makes Stripe send it again.
            raise RefundBeforePaymentError(payment.id)
        refund = _new_refund(
            uuid.uuid4(), payment, int(data["amount"]), str(data["currency"]).upper()
        )
        self._session.add(refund)
        return refund

    async def _set_payment_status(self, payment: Payment) -> None:
        returned = await self._total(payment.id, RefundStatus.succeeded)
        if returned >= payment.amount_minor:
            payment.status = PaymentStatus.refunded
        elif returned > 0:
            payment.status = PaymentStatus.partially_refunded
        else:
            payment.status = PaymentStatus.succeeded
        await self._session.flush()

    async def _lock_payment(self, condition: ColumnElement[bool]) -> Payment | None:
        """SELECT ... FOR UPDATE, reading the row again even if it is already loaded."""
        stmt = (
            select(Payment)
            .where(condition)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def _total(self, payment_id: uuid.UUID, *statuses: RefundStatus) -> int:
        stmt = select(func.coalesce(func.sum(Refund.amount_minor), 0)).where(
            Refund.payment_id == payment_id, Refund.status.in_(statuses)
        )
        # SUM over BIGINT comes back as Decimal; money stays an int.
        return int((await self._session.execute(stmt)).scalar_one())


def _new_refund(refund_id: uuid.UUID, payment: Payment, amount: int, currency: str) -> Refund:
    # Times are set here so the object is complete after the commit without another read.
    now = datetime.now(tz=UTC)
    return Refund(
        id=refund_id,
        payment_id=payment.id,
        amount_minor=amount,
        currency=currency,
        status=RefundStatus.pending,
        created_at=now,
        updated_at=now,
    )
