"""The Posting value object: one planned leg of a ledger transaction.

A Posting is an *intent* to debit or credit an account for an amount. Callers
(e.g. the payments service in Part 5) build a balanced set of Postings and hand
them to the ledger service, which turns them into immutable ledger rows. Keeping
this separate from the ORM model lets postings be built and reasoned about
without touching the database.
"""

import uuid
from dataclasses import dataclass

from app.ledger.models import LedgerDirection


@dataclass(frozen=True, slots=True)
class Posting:
    account_id: uuid.UUID
    direction: LedgerDirection
    amount_minor: int
    currency: str

    @classmethod
    def debit(cls, account_id: uuid.UUID, amount_minor: int, currency: str) -> "Posting":
        return cls(account_id, LedgerDirection.debit, amount_minor, currency)

    @classmethod
    def credit(cls, account_id: uuid.UUID, amount_minor: int, currency: str) -> "Posting":
        return cls(account_id, LedgerDirection.credit, amount_minor, currency)
