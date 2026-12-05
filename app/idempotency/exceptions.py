"""Idempotency domain exceptions.

Raised by the idempotency service; translated to HTTP responses in the API layer
(Part 5). Kept framework-free so the service stays unit-testable.
"""


class IdempotencyError(Exception):
    """Base class for all idempotency domain errors."""


class IdempotencyConflictError(IdempotencyError):
    """The Idempotency-Key was already used for a *different* request body."""

    def __init__(self, key: str) -> None:
        self.key = key
        super().__init__(
            f"Idempotency-Key '{key}' was already used for a different request",
        )
