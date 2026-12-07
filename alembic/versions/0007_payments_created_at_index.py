"""index payments.created_at

Revision ID: 0007_payments_created_at_index
Revises: 0006_reconciliation_breaks
Create Date: 2026-12-07

Reconciliation selects one day of payments; without this it reads the whole table.
Measurements are in perf/index-report.md.
"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0007_payments_created_at_index"
down_revision: str | None = "0006_reconciliation_breaks"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # CONCURRENTLY builds the index without blocking new payments while it runs.
    # Postgres only allows that outside a transaction, hence the autocommit block.
    # If it fails midway it leaves an INVALID index that must be dropped by hand.
    with op.get_context().autocommit_block():
        op.create_index(
            "ix_payments_created_at", "payments", ["created_at"], postgresql_concurrently=True
        )


def downgrade() -> None:
    with op.get_context().autocommit_block():
        op.drop_index("ix_payments_created_at", table_name="payments", postgresql_concurrently=True)
