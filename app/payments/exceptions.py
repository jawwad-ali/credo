"""Domain errors of the payments module, mapped to HTTP responses in app/core/errors.py."""

import uuid


class PaymentNotFoundError(Exception):
    def __init__(self, payment_id: uuid.UUID) -> None:
        super().__init__(f"Payment {payment_id} not found")


class PaymentNotRefundableError(Exception):
    def __init__(self, status: str) -> None:
        super().__init__(f"A payment that is {status} cannot be refunded")


class RefundTooLargeError(Exception):
    def __init__(self, left_minor: int) -> None:
        super().__init__(f"Only {left_minor} (minor units) of this payment can still be refunded")


class RefundBeforePaymentError(Exception):
    """A refund was reported for a payment we have not yet seen succeed."""

    def __init__(self, payment_id: uuid.UUID) -> None:
        super().__init__(f"Payment {payment_id} has not succeeded yet; send this again later")
