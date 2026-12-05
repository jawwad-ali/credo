"""WebhookEvent ORM model — the Stripe webhook dedupe log (spec section 9).

Every webhook Stripe delivers is recorded here keyed by its event id. Because
the id is the primary key, a duplicate delivery of the same event can never be
inserted twice — that unique constraint IS the dedupe. `processed_at` records
when we finished acting on the event (null = received but not yet handled).
"""

from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class WebhookEvent(Base):
    __tablename__ = "webhook_events"

    # The primary key IS the Stripe event id (e.g. "evt_..."), so a repeat
    # delivery collides on the PK and is rejected — that is the dedupe.
    id: Mapped[str] = mapped_column(String(255), primary_key=True)
    type: Mapped[str] = mapped_column(String(255))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    processed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
