"""Account balance maintenance.

A balance is a *cached running total* that must move in lock-step with the
ledger. `apply_postings` updates every affected account's balance in the SAME
DB transaction as the entries (the caller owns the commit), so the two can never
drift apart.

Two production details live here:

* **Row locking.** Each balance row is read with ``SELECT ... FOR UPDATE`` so two
  concurrent transactions can't both read the same old value and then overwrite
  each other — the classic "lost update" race.
* **Stable lock order.** Rows are locked in sorted account-id order so two
  transactions touching the same accounts can never deadlock by grabbing the
  locks in opposite orders.

Balances use the debit-positive convention: a debit adds, a credit subtracts, so
``balance_minor == sum(debits) - sum(credits)`` and stays re-derivable from the
immutable entries.
"""

import uuid
from collections import defaultdict
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.accounts.exceptions import AccountBalanceNotFoundError
from app.accounts.models import Account, AccountBalance
from app.accounts.schemas import AccountResponse
from app.ledger.models import LedgerDirection
from app.ledger.posting import Posting


def compute_deltas(postings: Sequence[Posting]) -> dict[uuid.UUID, int]:
    """Net signed change per account: debit adds, credit subtracts.

    Pure function (no DB) so the convention can be unit-tested on its own.
    """
    deltas: defaultdict[uuid.UUID, int] = defaultdict(int)
    for posting in postings:
        sign = 1 if posting.direction is LedgerDirection.debit else -1
        deltas[posting.account_id] += sign * posting.amount_minor
    return dict(deltas)


class BalanceService:
    """Reads and updates account balances within the caller's transaction."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def apply_postings(self, postings: Sequence[Posting]) -> None:
        """Apply the postings' net deltas to each account balance, row-locked.

        Flushes but does not commit — the caller commits the whole unit of work.
        """
        deltas = compute_deltas(postings)
        for account_id in sorted(deltas):  # stable lock order avoids deadlocks
            balance = await self._lock_balance(account_id)
            balance.balance_minor += deltas[account_id]
        await self._session.flush()

    async def get_balance(self, account_id: uuid.UUID) -> AccountBalance:
        """Return the current balance row (no lock) or raise if it is missing."""
        balance = await self._session.get(AccountBalance, account_id)
        if balance is None:
            raise AccountBalanceNotFoundError(account_id)
        return balance

    async def list_accounts(self) -> list[AccountResponse]:
        """Every account with its balance. Not paged: accounts are only seeded today."""
        stmt = (
            select(Account, AccountBalance)
            .join(AccountBalance, AccountBalance.account_id == Account.id)
            .order_by(Account.id)
        )
        return [
            AccountResponse(
                id=account.id,
                name=account.name,
                type=account.type,
                currency=account.currency,
                balance_minor=balance.balance_minor,
                updated_at=balance.updated_at,
            )
            for account, balance in (await self._session.execute(stmt)).all()
        ]

    async def _lock_balance(self, account_id: uuid.UUID) -> AccountBalance:
        """SELECT ... FOR UPDATE the balance row so no other txn can touch it."""
        stmt = (
            select(AccountBalance).where(AccountBalance.account_id == account_id).with_for_update()
        )
        result = await self._session.execute(stmt)
        balance = result.scalar_one_or_none()
        if balance is None:
            raise AccountBalanceNotFoundError(account_id)
        return balance
