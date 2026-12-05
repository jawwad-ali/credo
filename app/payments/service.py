"""Payment orchestration: create a payment and its Stripe PaymentIntent.

From Phase 2, creating a payment no longer captures it inline. Instead it
records the payment (status ``created``) and creates a Stripe PaymentIntent in
test mode; the money actually moves only when Stripe confirms success via a
webhook (see the webhooks module), which is the source of truth. So the ledger
posting lives on the webhook path, not here.

The service owns no transaction of its own: writes go through the caller's
session, so the payment row and the idempotency record commit together.
"""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.payments.models import Payment, PaymentStatus
from app.payments.stripe_gateway import PaymentGateway


class PaymentService:
    """Creates payments and their Stripe PaymentIntents."""

    def __init__(self, session: AsyncSession, gateway: PaymentGateway) -> None:
        self._session = session
        self._gateway = gateway

    async def create_payment(
        self,
        *,
        amount_minor: int,
        currency: str,
        customer_account_id: uuid.UUID,
        idempotency_key: str,
        external_ref: str | None = None,
    ) -> tuple[Payment, str | None]:
        """Record a payment and open a Stripe PaymentIntent.

        Returns the payment and the PaymentIntent's client_secret (what a
        frontend would use to confirm the card). Flushes but does not commit —
        the caller owns the atomic boundary.
        """
        payment = Payment(
            amount_minor=amount_minor,
            currency=currency,
            customer_account_id=customer_account_id,
            external_ref=external_ref,
            status=PaymentStatus.created,
        )
        self._session.add(payment)
        await self._session.flush()  # assigns payment.id

        # Pass the client's idempotency key through to Stripe so a retried POST
        # never opens a second PaymentIntent for the same request.
        intent = await self._gateway.create_payment_intent(
            amount_minor=amount_minor,
            currency=currency,
            idempotency_key=idempotency_key,
            metadata={"payment_id": str(payment.id)},
        )
        payment.stripe_payment_intent_id = intent.id
        await self._session.flush()
        return payment, intent.client_secret
