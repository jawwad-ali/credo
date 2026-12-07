"""reconciliation_breaks: ledger-vs-provider disagreements

Revision ID: 0006_reconciliation_breaks
Revises: 0005_notifications
Create Date: 2026-12-07

Adds the reconciliation_breaks table (Phase 5), indexed by run_date because breaks
are always looked up per day.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0006_reconciliation_breaks"
down_revision: str | None = "0005_notifications"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "reconciliation_breaks",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("run_date", sa.Date(), nullable=False),
        sa.Column("payment_id", sa.Uuid(), nullable=True),
        sa.Column(
            "kind",
            sa.Enum(
                "missing_in_ledger",
                "missing_in_provider",
                "amount_mismatch",
                "status_mismatch",
                name="break_kind",
            ),
            nullable=False,
        ),
        sa.Column("details", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_reconciliation_breaks_run_date", "reconciliation_breaks", ["run_date"])


def downgrade() -> None:
    # The index drops with the table; the enum type does not.
    op.drop_table("reconciliation_breaks")
    sa.Enum(name="break_kind").drop(op.get_bind())
