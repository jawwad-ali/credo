"""processed_events: per-consumer idempotency log

Revision ID: 0004_processed_events
Revises: 0003_outbox
Create Date: 2026-12-06

Adds the processed_events table (Phase 3). A consumer records (consumer_group,
event_id) before acting; the composite primary key makes handling the same event
twice impossible, so effects like posting the ledger happen exactly once even
though Kafka delivery is at-least-once.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0004_processed_events"
down_revision: str | None = "0003_outbox"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "processed_events",
        sa.Column("consumer_group", sa.String(255), primary_key=True),
        sa.Column("event_id", sa.Uuid(), primary_key=True),
        sa.Column(
            "processed_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_table("processed_events")
