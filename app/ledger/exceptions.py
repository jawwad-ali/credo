"""Ledger domain exceptions.

Raised by the ledger service and translated to HTTP responses in the API layer
(Part 5). Keeping them as domain exceptions (not HTTPException) lets the ledger
be used and tested without any web framework.
"""


class LedgerError(Exception):
    """Base class for all ledger domain errors."""


class InvalidPostingError(LedgerError):
    """The postings are structurally invalid (too few legs, non-positive amount,
    or more than one currency)."""


class UnbalancedTransactionError(LedgerError):
    """Total debits do not equal total credits — the core invariant is violated."""

    def __init__(self, debit_minor: int, credit_minor: int) -> None:
        self.debit_minor = debit_minor
        self.credit_minor = credit_minor
        super().__init__(
            f"Unbalanced transaction: debits={debit_minor} != credits={credit_minor}",
        )
