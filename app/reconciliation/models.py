"""ReconciliationBreak ORM model (spec section 8).

A "break" is one disagreement between our ledger and the payment provider on a
given day. The job only records it; it never edits money to make the two agree,
because ledger entries are immutable and someone has to decide which side is right.

``payment_id`` is nullable and deliberately not a foreign key: a break can be about
a charge Stripe has and we have no payment for, and recording a problem must not
fail because the data it describes is itself broken.
"""

import uuid
from datetime import date, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import Date, DateTime, Enum, Uuid, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class BreakKind(StrEnum):
    """The four ways the two sides can disagree."""

    missing_in_ledger = "missing_in_ledger"  # Stripe took money, we never recorded it
    missing_in_provider = "missing_in_provider"  # we recorded money Stripe doesn't have
    amount_mismatch = "amount_mismatch"  # both have it, with different amounts
    status_mismatch = "status_mismatch"  # both have it, but disagree on the outcome


class ReconciliationBreak(Base):
    __tablename__ = "reconciliation_breaks"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    # The business day that was checked, not the time the job ran.
    run_date: Mapped[date] = mapped_column(Date, index=True)
    payment_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    kind: Mapped[BreakKind] = mapped_column(Enum(BreakKind, name="break_kind"))
    # Both sides' values, so the break can be investigated later without re-running.
    details: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
