"""Book the processing fee Stripe keeps from each succeeded payment.

The fee is not in the success webhook: with async capture Stripe works it out a
little later (usually seconds, documented as up to an hour). So the capture is
booked first, and this service comes back for the fee. It looks for captured
payments that have no fee recorded and asks Stripe for each one.

Why polling instead of another webhook: a webhook can be missed, while a poll
simply tries again, and it also picks up payments from before this existed.

Exactly once: the stripe_fees row (primary key = payment) and the two ledger
entries are committed together. A second attempt collides on the key.
"""

import logging
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Protocol

from sqlalchemy import exists, select, tuple_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.accounts.service import BalanceService
from app.ledger.models import LedgerEntry
from app.ledger.service import LedgerService
from app.payments.models import MONEY_RECEIVED_STATUSES, Payment, StripeFee
from app.payments.postings import build_stripe_fee_postings
from app.payments.stripe_gateway import PaymentFee, PaymentProviderError

logger = logging.getLogger(__name__)

# Payments older than this are no longer asked about. Far longer than Stripe needs,
# and it stops a payment Stripe can never answer for being retried forever.
_LOOKBACK = timedelta(days=7)
_PAGE_SIZE = 100
# After this many failures in a row Stripe is probably down: stop until next pass.
_MAX_CONSECUTIVE_FAILURES = 5


class FeeProvider(Protocol):
    """The only thing fee booking needs from the provider."""

    async def get_payment_fee(self, intent_id: str) -> PaymentFee | None: ...


class FeeSync:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        provider: FeeProvider,
        *,
        page_size: int = _PAGE_SIZE,
    ) -> None:
        self._sessions = session_factory
        self._provider = provider
        self._page_size = page_size

    async def run_once(self) -> int:
        """Try every captured payment that still has no fee; return how many were recorded."""
        since = datetime.now(tz=UTC) - _LOOKBACK
        after: tuple[datetime, uuid.UUID] | None = None
        recorded = failures = 0

        # Page through all of them, so payments that keep failing cannot keep
        # newer ones from ever being reached.
        while page := await self._pending(since, after):
            after = (page[-1].created_at, page[-1].id)
            for payment in page:
                try:
                    # No database transaction is open while Stripe is called.
                    fee = await self._provider.get_payment_fee(
                        payment.stripe_payment_intent_id or ""
                    )
                except PaymentProviderError:
                    failures += 1
                    logger.warning(
                        "stripe_fee_lookup_failed",
                        extra={"payment_id": payment.id},
                        exc_info=True,
                    )
                    if failures >= _MAX_CONSECUTIVE_FAILURES:
                        return recorded
                    continue
                failures = 0
                if fee is not None and await self._record(payment, fee):
                    recorded += 1
        return recorded

    async def _pending(
        self, since: datetime, after: tuple[datetime, uuid.UUID] | None
    ) -> Sequence[Payment]:
        captured = exists().where(
            LedgerEntry.payment_id == Payment.id,
            # Lets Postgres skip older monthly partitions.
            LedgerEntry.created_at >= since - timedelta(hours=1),
        )
        stmt = (
            select(Payment)
            .where(
                Payment.created_at >= since,
                # A payment refunded before its fee arrived still cost us that fee.
                Payment.status.in_(MONEY_RECEIVED_STATUSES),
                Payment.stripe_payment_intent_id.is_not(None),
                captured,
                ~exists().where(StripeFee.payment_id == Payment.id),
            )
            .order_by(Payment.created_at, Payment.id)
            .limit(self._page_size)
        )
        if after is not None:
            stmt = stmt.where(tuple_(Payment.created_at, Payment.id) > after)
        async with self._sessions() as session:
            return (await session.execute(stmt)).scalars().all()

    async def _record(self, payment: Payment, fee: PaymentFee) -> bool:
        """Save the fee and book it, in one transaction. False if already recorded."""
        async with self._sessions() as session:
            row = StripeFee(
                payment_id=payment.id,
                balance_transaction_id=fee.balance_transaction_id,
                fee_minor=fee.fee_minor,
                currency=fee.currency,
            )
            session.add(row)
            try:
                await session.flush()  # claims the payment before any money is booked
            except IntegrityError:
                return False  # another pass or instance got there first

            if fee.currency != payment.currency:
                # The ledger does no FX. The fee is kept here for someone to handle.
                logger.warning(
                    "stripe_fee_currency_differs",
                    extra={
                        "payment_id": payment.id,
                        "payment_currency": payment.currency,
                        "fee_currency": fee.currency,
                    },
                )
            elif fee.fee_minor > 0:
                postings = build_stripe_fee_postings(fee.fee_minor, fee.currency)
                row.transaction_id = await LedgerService(session).post_transaction(
                    postings, payment_id=payment.id
                )
                await BalanceService(session).apply_postings(postings)
            await session.commit()
            return True
