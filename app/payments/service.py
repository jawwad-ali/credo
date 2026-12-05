"""Payment orchestration: create a payment and capture it.

In Phase 1 (no Stripe yet) creating a payment also immediately *captures* it: it
records the payment, posts the balanced ledger entries, updates the account
balances, and marks the payment succeeded — all inside ONE transaction that the
endpoint commits. Stripe (Phase 2) will later split this into authorize/capture.

The service owns no transaction of its own: every write goes through the session
the caller passes in, so the payment row, the ledger entries, the balance
updates (and the idempotency record, wired in 5c) commit together or not at all.
"""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.accounts.constants import DEMO_MERCHANT_ACCOUNT_ID
from app.accounts.service import BalanceService
from app.ledger.service import LedgerService
from app.payments.models import Payment, PaymentStatus
from app.payments.postings import build_capture_postings


class PaymentService:
    """Creates and captures payments, keeping the ledger and balances in sync."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._ledger = LedgerService(session)
        self._balances = BalanceService(session)

    async def create_payment(
        self,
        *,
        amount_minor: int,
        currency: str,
        customer_account_id: uuid.UUID,
        external_ref: str | None = None,
    ) -> Payment:
        """Record a payment, capture it to the ledger, and return it.

        Flushes but does not commit — the caller owns the atomic boundary.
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

        # For the MVP every payment settles to the single demo merchant;
        # per-merchant routing comes with multi-merchant support later.
        postings = build_capture_postings(amount_minor, currency, DEMO_MERCHANT_ACCOUNT_ID)
        await self._ledger.post_transaction(postings, payment_id=payment.id)
        await self._balances.apply_postings(postings)

        payment.status = PaymentStatus.succeeded
        await self._session.flush()
        return payment
