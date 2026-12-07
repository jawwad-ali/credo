"""notifications: the notification service's sent-receipts log

Revision ID: 0005_notifications
Revises: 0004_processed_events
Create Date: 2026-12-06

Adds the notifications table (Phase 4). "Sending" a receipt records a row here; the
unique constraint on event_id makes a duplicate receipt impossible, so the
notification service is idempotent over at-least-once Kafka delivery.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0005_notifications"
down_revision: str | None = "0004_processed_events"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "notifications",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("payment_id", sa.Uuid(), nullable=False),
        sa.Column("channel", sa.String(32), nullable=False),
        sa.Column("recipient", sa.String(255), nullable=False),
        sa.Column("amount_minor", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint("event_id", name="uq_notifications_event_id"),
    )


def downgrade() -> None:
    op.drop_table("notifications")
