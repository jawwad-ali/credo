"""Payment ORM models: the payment and its status enum (the state machine, spec
section 12), plus the Stripe processing fee recorded against a payment.

Money is stored as an integer in the smallest currency unit (`amount_minor`),
never a float, so arithmetic is exact. A CHECK constraint keeps it positive.
"""

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    String,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class PaymentStatus(StrEnum):
    """Lifecycle of a payment. Phase 1 uses created -> succeeded (via capture);
    authorized/captured become meaningful with Stripe in Phase 2."""

    created = "created"
    authorized = "authorized"
    captured = "captured"
    succeeded = "succeeded"
    failed = "failed"
    refunded = "refunded"
    partially_refunded = "partially_refunded"


# The customer's money reached us, whether or not some of it has gone back since.
MONEY_RECEIVED_STATUSES = (
    PaymentStatus.succeeded,
    PaymentStatus.partially_refunded,
    PaymentStatus.refunded,
)


class RefundStatus(StrEnum):
    """pending -> succeeded or failed. A succeeded refund can still fail later (the
    customer's bank may turn it down); failed is final."""

    pending = "pending"
    succeeded = "succeeded"
    failed = "failed"


class Payment(Base):
    __tablename__ = "payments"
    __table_args__ = (CheckConstraint("amount_minor > 0", name="ck_payments_amount_positive"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    external_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3))
    status: Mapped[PaymentStatus] = mapped_column(
        Enum(PaymentStatus, name="payment_status"),
        default=PaymentStatus.created,
    )
    # Set in Phase 2; unique so a Stripe PaymentIntent maps to one payment.
    stripe_payment_intent_id: Mapped[str | None] = mapped_column(
        String(255),
        unique=True,
        nullable=True,
    )
    customer_account_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("accounts.id"))
    # Indexed: reconciliation reads payments one day at a time.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        index=True,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )


class StripeFee(Base):
    """What Stripe kept from one payment, as its balance transaction reports it.

    The primary key is the payment, so a fee can be recorded only once however
    often the fee worker sees that payment.
    """

    __tablename__ = "stripe_fees"
    __table_args__ = (CheckConstraint("fee_minor >= 0", name="ck_stripe_fees_not_negative"),)

    payment_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("payments.id"), primary_key=True)
    balance_transaction_id: Mapped[str] = mapped_column(String(255), unique=True)
    fee_minor: Mapped[int] = mapped_column(BigInteger)
    # The currency Stripe settled in, which can differ from the payment's.
    currency: Mapped[str] = mapped_column(String(3))
    # The ledger transaction that booked the fee. NULL when nothing was booked: a
    # zero fee, or a fee in a different currency (the ledger does no FX).
    transaction_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )


class Refund(Base):
    """Money given back from one payment, in full or in part.

    The row is written before Stripe is asked and stays ``pending`` until a webhook
    reports what happened, so an unanswered refund still holds its share of the money.
    """

    __tablename__ = "refunds"
    __table_args__ = (CheckConstraint("amount_minor > 0", name="ck_refunds_amount_positive"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    payment_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("payments.id"), index=True)
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3))
    status: Mapped[RefundStatus] = mapped_column(
        Enum(RefundStatus, name="refund_status"),
        default=RefundStatus.pending,
    )
    # NULL until Stripe has answered.
    stripe_refund_id: Mapped[str | None] = mapped_column(String(255), unique=True, nullable=True)
    failure_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )
