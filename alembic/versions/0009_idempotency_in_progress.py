"""idempotency keys can be in progress (response not stored yet)

Revision ID: 0009_idempotency_in_progress
Revises: 0008_partition_ledger_entries
Create Date: 2026-12-08

The payment endpoint now stores the key BEFORE calling Stripe and the response
AFTER. Between the two, the response is NULL, which means "in progress". Those
columns therefore become nullable.
"""

from collections.abc import Sequence

from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0009_idempotency_in_progress"
down_revision: str | None = "0008_partition_ledger_entries"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column("idempotency_keys", "response_status", nullable=True)
    op.alter_column("idempotency_keys", "response_body", nullable=True)


def downgrade() -> None:
    # Rows still in progress have no response to restore, so they are removed.
    # A client retrying one of them simply starts again.
    op.execute("DELETE FROM idempotency_keys WHERE response_status IS NULL")
    op.alter_column("idempotency_keys", "response_status", nullable=False)
    op.alter_column(
        "idempotency_keys",
        "response_body",
        existing_type=postgresql.JSONB(),
        nullable=False,
    )
