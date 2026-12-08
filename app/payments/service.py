"""Payment orchestration: record a payment, then open its Stripe PaymentIntent.

From Phase 2, creating a payment no longer captures it inline. It records the
payment (status ``created``) and creates a Stripe PaymentIntent in test mode; the
money moves only when Stripe confirms success via a webhook, which is the source of
truth. So the ledger posting lives on the webhook path, not here.

The creation is split in two so that no database transaction is open while Stripe
is called (a slow Stripe call must not hold a database connection):
  1. ``record_created``: insert the payment row (caller commits).
  2. ``open_intent``: call Stripe, then attach the PaymentIntent id (caller commits).

The payment id is derived from the client's Idempotency-Key, so a retry after a
crash finds the same row instead of creating a second payment.
"""

import uuid
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.payments.models import Payment, PaymentStatus
from app.payments.stripe_gateway import PaymentGateway

# Fixed namespace so the same key always maps to the same payment id.
_PAYMENT_ID_NAMESPACE = uuid.UUID("6f1c2a7e-3b9d-4e8a-9c2f-5d7b1a0e4c11")


def payment_id_for(idempotency_key: str) -> uuid.UUID:
    """The payment id for a request: the same key always gives the same id."""
    return uuid.uuid5(_PAYMENT_ID_NAMESPACE, idempotency_key)


class PaymentService:
    """Creates payments and their Stripe PaymentIntents."""

    def __init__(self, session: AsyncSession, gateway: PaymentGateway) -> None:
        self._session = session
        self._gateway = gateway

    async def record_created(
        self,
        *,
        payment_id: uuid.UUID,
        amount_minor: int,
        currency: str,
        customer_account_id: uuid.UUID,
        external_ref: str | None = None,
        created_at: datetime,
    ) -> Payment:
        """Insert the payment in state ``created`` (flushes; the caller commits).

        ``created_at`` is passed in, not left to the database, so the object is
        complete after the commit without an extra read.
        """
        payment = Payment(
            id=payment_id,
            amount_minor=amount_minor,
            currency=currency,
            customer_account_id=customer_account_id,
            external_ref=external_ref,
            status=PaymentStatus.created,
            created_at=created_at,
            updated_at=created_at,
        )
        self._session.add(payment)
        await self._session.flush()
        return payment

    async def open_intent(self, payment: Payment, *, idempotency_key: str) -> str | None:
        """Create the Stripe PaymentIntent and attach its id (caller commits).

        Returns the client_secret a frontend uses to confirm the card. Stripe's own
        idempotency key is ours, so calling again after a crash returns the same
        PaymentIntent instead of a second one.
        """
        intent = await self._gateway.create_payment_intent(
            amount_minor=payment.amount_minor,
            currency=payment.currency,
            idempotency_key=idempotency_key,
            metadata={"payment_id": str(payment.id)},
        )
        payment.stripe_payment_intent_id = intent.id
        await self._session.flush()
        return intent.client_secret
