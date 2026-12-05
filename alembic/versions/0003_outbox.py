"""outbox: transactional outbox for Kafka events

Revision ID: 0003_outbox
Revises: 0002_webhook_events
Create Date: 2026-12-05

Adds the outbox table (Phase 3). Rows are inserted in the same transaction as a
payment state change; a relay later publishes unpublished rows to Kafka and
stamps published_at. A partial index on unpublished rows (published_at IS NULL)
keeps the relay's poll query small as the table grows.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0003_outbox"
down_revision: str | None = "0002_webhook_events"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "outbox",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("aggregate_id", sa.Uuid(), nullable=False),
        sa.Column("topic", sa.String(255), nullable=False),
        sa.Column("event_type", sa.String(255), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
    )
    # Partial index: only unpublished rows, ordered oldest-first — exactly the
    # relay's query. Published rows leave the index, so it stays tiny.
    op.create_index(
        "ix_outbox_unpublished",
        "outbox",
        ["created_at"],
        postgresql_where=sa.text("published_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_outbox_unpublished", table_name="outbox")
    op.drop_table("outbox")
