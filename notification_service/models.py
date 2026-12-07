"""Notification ORM model — the service's "sent receipts" log.

The service doesn't send real email in the MVP; "sending" a receipt means writing
a row here (plus a log line). The UNIQUE constraint on ``event_id`` is also the
service's idempotency guard: a replayed event cannot insert a second receipt, so a
customer is never notified twice for one payment. (A different technique from the
ledger worker's processed_events pre-check — same guarantee, exactly-once effect.)
"""

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, String, UniqueConstraint, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (UniqueConstraint("event_id", name="uq_notifications_event_id"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    # Unique: one receipt per source event — this is the idempotency guard.
    event_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    payment_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    channel: Mapped[str] = mapped_column(String(32))  # e.g. "email" (faked in MVP)
    recipient: Mapped[str] = mapped_column(String(255))
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
