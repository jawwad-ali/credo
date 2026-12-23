"""Pydantic request/response models for the payments API.

These are the API *contract* — separate from the ORM models, so the database
shape and the public shape can evolve independently. FastAPI validates incoming
JSON against the request model (a bad body is a 422 before our code runs) and
serializes the response from the ORM object via `from_attributes`.
"""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.accounts.constants import DEFAULT_CURRENCY
from app.payments.models import PaymentStatus, RefundStatus


class CreatePaymentRequest(BaseModel):
    """Body for POST /payments."""

    amount_minor: int = Field(gt=0, description="Amount in the smallest unit, e.g. cents.")
    currency: str = Field(
        pattern=r"^[A-Z]{3}$", description=f"ISO 4217 code. Only {DEFAULT_CURRENCY} for now."
    )
    customer_account_id: uuid.UUID = Field(description="Account id of the paying customer.")
    external_ref: str | None = Field(
        default=None, max_length=255, description="Caller's own reference."
    )

    @field_validator("currency")
    @classmethod
    def _ledger_currency_only(cls, value: str) -> str:
        """Every account is in one currency; another one would be added to it as is."""
        if value != DEFAULT_CURRENCY:
            raise ValueError(
                f"only {DEFAULT_CURRENCY} is accepted: the ledger does no currency exchange"
            )
        return value


class PaymentResponse(BaseModel):
    """What the API returns for a payment (GET, and the base for create)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    status: PaymentStatus
    amount_minor: int
    currency: str
    customer_account_id: uuid.UUID
    external_ref: str | None
    stripe_payment_intent_id: str | None
    created_at: datetime


class PaymentListResponse(BaseModel):
    """One page of GET /payments, newest first."""

    items: list[PaymentResponse]
    next_cursor: str | None = Field(description="Pass back as `cursor`; null on the last page.")


class CreatePaymentResponse(PaymentResponse):
    """POST /payments response: the payment plus the PaymentIntent client_secret
    a frontend would use to confirm the card."""

    client_secret: str | None = None


class RefundRequest(BaseModel):
    """Body for POST /payments/{id}/refund. No body, or no amount, means all that is left."""

    # A misspelt field must be rejected: ignored, it would turn a partial refund into a full one.
    model_config = ConfigDict(extra="forbid")

    amount_minor: int | None = Field(
        default=None, gt=0, description="Amount in the smallest unit, e.g. cents."
    )


class RefundResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    payment_id: uuid.UUID
    status: RefundStatus
    amount_minor: int
    currency: str
    stripe_refund_id: str | None
    created_at: datetime
