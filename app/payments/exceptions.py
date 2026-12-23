"""Domain errors of the payments module, mapped to HTTP responses in app/core/errors.py."""

import uuid


class PaymentNotFoundError(Exception):
    def __init__(self, payment_id: uuid.UUID) -> None:
        super().__init__(f"Payment {payment_id} not found")


class PaymentNotRefundableError(Exception):
    def __init__(self, status: str) -> None:
        super().__init__(f"A payment that is {status} cannot be refunded")


class RefundTooLargeError(Exception):
    def __init__(self, left_minor: int, currency: str) -> None:
        # People read this, so it is not written in cents. Two places holds for USD,
        # the only currency accepted; others have none or three.
        left = f"{left_minor // 100:,}.{left_minor % 100:02d} {currency}"
        super().__init__(f"Only {left} of this payment can still be refunded")


class RefundBeforePaymentError(Exception):
    """A refund was reported for a payment we have not yet seen succeed."""

    def __init__(self, payment_id: uuid.UUID) -> None:
        super().__init__(f"Payment {payment_id} has not succeeded yet; send this again later")
