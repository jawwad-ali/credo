"""OutboxEvent ORM model — the transactional outbox (spec sections 8 & 10).

In the SAME DB transaction that changes payment state, we insert a row here
describing what happened. A separate relay process later reads unpublished rows,
publishes them to Kafka, and stamps ``published_at``. This is the outbox pattern:
because the state change and the outbox insert commit together, an event is never
lost even if the app crashes before it can publish — the relay picks it up on its
next pass.

``id`` doubles as the event id carried in the payload, so a downstream consumer
can dedupe by it. ``published_at`` null means "not yet published"; a partial index
over exactly those rows keeps the relay's scan tiny as the table grows.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Index, String, Uuid, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class OutboxEvent(Base):
    __tablename__ = "outbox"
    __table_args__ = (
        # The relay only ever reads unpublished rows, oldest first. A partial
        # index over just those rows stays small because published rows drop out
        # of it, so the poll query never slows down as history accumulates.
        Index(
            "ix_outbox_unpublished",
            "created_at",
            postgresql_where=text("published_at IS NULL"),
        ),
    )

    # Also the event id carried inside the payload, so consumers dedupe by it.
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    aggregate_id: Mapped[uuid.UUID] = mapped_column(Uuid)  # the payment this event is about
    topic: Mapped[str] = mapped_column(String(255))
    event_type: Mapped[str] = mapped_column(String(255))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
