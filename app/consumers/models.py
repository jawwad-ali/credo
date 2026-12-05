"""ProcessedEvent ORM model — a consumer's "already handled" log (spec section 10).

Kafka delivers at-least-once, so a consumer can see the same event twice. Before
acting on an event, a consumer records (its group, the event id) here; the
composite primary key means a second attempt to record the same event collides
and fails, so the effect (e.g. posting the ledger) happens exactly once. Keyed by
consumer_group too, so different consumers each track their own progress.
"""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ProcessedEvent(Base):
    __tablename__ = "processed_events"

    consumer_group: Mapped[str] = mapped_column(String(255), primary_key=True)
    event_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    processed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
