"""Account domain exceptions.

Raised by the account/balance service; translated to HTTP responses in the API
layer (Part 5). Kept framework-free so the services stay unit-testable.
"""

import uuid


class AccountError(Exception):
    """Base class for all account domain errors."""


class AccountBalanceNotFoundError(AccountError):
    """No balance row exists for the given account id."""

    def __init__(self, account_id: uuid.UUID) -> None:
        self.account_id = account_id
        super().__init__(f"No balance row for account {account_id}")
