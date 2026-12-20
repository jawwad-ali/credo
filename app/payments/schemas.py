"""Pydantic request/response models for the payments API.

These are the API *contract* — separate from the ORM models, so the database
shape and the public shape can evolve independently. FastAPI validates incoming
JSON against the request model (a bad body is a 422 before our code runs) and
serializes the response from the ORM object via `from_attributes`.
"""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.payments.models import PaymentStatus


class CreatePaymentRequest(BaseModel):
    """Body for POST /payments."""

    amount_minor: int = Field(gt=0, description="Amount in the smallest unit, e.g. cents.")
    currency: str = Field(pattern=r"^[A-Z]{3}$", description="ISO 4217 code, e.g. USD.")
    customer_account_id: uuid.UUID = Field(description="Account id of the paying customer.")
    external_ref: str | None = Field(
        default=None, max_length=255, description="Caller's own reference."
    )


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
