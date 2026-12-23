"""The double-entry ledger engine.

`post_transaction` is the ONE way money is recorded. It takes a set of postings,
checks the double-entry invariant, and writes them as immutable LedgerEntry rows
that share a single transaction_id.

It flushes but does NOT commit: the caller owns the transaction boundary, so the
entries, the balance updates (Part 3), and the payment status change all commit
together as one atomic unit (all-or-nothing).
"""

import uuid
from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.accounts.constants import CASH_ACCOUNT_ID, FEES_ACCOUNT_ID
from app.accounts.models import Account
from app.db.filters import equals_any
from app.ledger.exceptions import InvalidPostingError, UnbalancedTransactionError
from app.ledger.models import LedgerDirection, LedgerEntry
from app.ledger.posting import Posting
from app.ledger.schemas import LedgerEntryResponse

# A transaction needs at least one debit and one credit.
MIN_LEGS = 2


def validate_postings(postings: Sequence[Posting]) -> None:
    """Raise if `postings` are not a valid, balanced double-entry transaction.

    Pure function (no DB), so the invariant can be unit-tested directly.
    """
    if len(postings) < MIN_LEGS:
        raise InvalidPostingError("A transaction needs at least two legs (a debit and a credit).")

    currencies = {p.currency for p in postings}
    if len(currencies) != 1:
        raise InvalidPostingError(f"All legs must share one currency, got {sorted(currencies)}.")

    if any(p.amount_minor <= 0 for p in postings):
        raise InvalidPostingError("Every posting amount must be a positive integer (minor units).")

    debit_minor = sum(p.amount_minor for p in postings if p.direction is LedgerDirection.debit)
    credit_minor = sum(p.amount_minor for p in postings if p.direction is LedgerDirection.credit)
    if debit_minor != credit_minor:
        raise UnbalancedTransactionError(debit_minor, credit_minor)


class LedgerService:
    """Records balanced transactions as immutable ledger entries."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def post_transaction(
        self,
        postings: Sequence[Posting],
        *,
        payment_id: uuid.UUID | None = None,
    ) -> uuid.UUID:
        """Validate and record a balanced transaction; return its transaction_id."""
        validate_postings(postings)

        transaction_id = uuid.uuid4()
        entries = [
            LedgerEntry(
                transaction_id=transaction_id,
                account_id=posting.account_id,
                direction=posting.direction,
                amount_minor=posting.amount_minor,
                currency=posting.currency,
                payment_id=payment_id,
            )
            for posting in postings
        ]
        self._session.add_all(entries)
        await self._session.flush()
        return transaction_id

    async def entries_for_payment(self, payment_id: uuid.UUID) -> list[LedgerEntryResponse]:
        """A payment's entries with their account names, oldest transaction first."""
        stmt = (
            select(LedgerEntry, Account.name)
            .join(Account, Account.id == LedgerEntry.account_id)
            .where(LedgerEntry.payment_id == payment_id)
            .order_by(
                LedgerEntry.created_at,
                LedgerEntry.transaction_id,
                LedgerEntry.direction,  # debit sorts before credit
                Account.name,
            )
        )
        return [
            LedgerEntryResponse(
                id=entry.id,
                transaction_id=entry.transaction_id,
                account_id=entry.account_id,
                account_name=name,
                direction=entry.direction,
                amount_minor=entry.amount_minor,
                currency=entry.currency,
                created_at=entry.created_at,
            )
            for entry, name in (await self._session.execute(stmt)).all()
        ]

    async def captured_totals(self, payment_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, int]:
        """Money received per payment. A payment with no capture is absent.

        Only the capture's debit to CASH counts. A payment has other debits too (the
        Stripe fee, a refund that was turned down), and adding those in would
        overstate what the customer paid. A capture is the one transaction that
        earns the platform its fee.
        """
        captures = select(LedgerEntry.transaction_id).where(
            equals_any(LedgerEntry.payment_id, payment_ids),
            LedgerEntry.account_id == FEES_ACCOUNT_ID,
            LedgerEntry.direction == LedgerDirection.credit,
        )
        stmt = (
            select(LedgerEntry.payment_id, func.sum(LedgerEntry.amount_minor))
            .where(
                equals_any(LedgerEntry.payment_id, payment_ids),
                LedgerEntry.account_id == CASH_ACCOUNT_ID,
                LedgerEntry.direction == LedgerDirection.debit,
                LedgerEntry.transaction_id.in_(captures),
            )
            .group_by(LedgerEntry.payment_id)
        )
        # SUM over BIGINT comes back as Decimal; money stays an int.
        return {
            payment_id: int(total)
            for payment_id, total in (await self._session.execute(stmt)).all()
            if payment_id is not None
        }
