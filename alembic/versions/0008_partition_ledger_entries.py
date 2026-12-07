"""partition ledger_entries by month

Revision ID: 0008_partition_ledger_entries
Revises: 0007_payments_created_at_index
Create Date: 2026-12-07

Postgres cannot turn an existing table into a partitioned one, so this builds a
partitioned table, copies every entry, checks the copy row by row, and only then
drops the old table. It all runs in one transaction: if anything fails, the ledger
is left exactly as it was.

Ledger writes wait while this runs. That is fine here; a large live ledger would
need a copy-in-batches approach instead.

The primary key becomes (id, created_at) because Postgres requires the partition
column in it. Nothing has a foreign key to ledger_entries.

`payments` is deliberately NOT partitioned: see perf/partition-report.md.
"""

from collections.abc import Sequence
from datetime import UTC, date, datetime

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0008_partition_ledger_entries"
down_revision: str | None = "0007_payments_created_at_index"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# app/ledger/partitions.py keeps adding months later. Copied, not imported:
# migrations are frozen and must not depend on app code.
_MONTHS_AHEAD = 12
_INDEXED_COLUMNS = ("transaction_id", "account_id", "payment_id")

_CONSTRAINTS = """
    CONSTRAINT fk_ledger_account FOREIGN KEY (account_id) REFERENCES accounts (id),
    CONSTRAINT fk_ledger_payment FOREIGN KEY (payment_id) REFERENCES payments (id),
    CONSTRAINT ck_ledger_amount_positive CHECK (amount_minor > 0)
"""


def upgrade() -> None:
    _set_aside_current_table()
    op.execute(
        f"""
        CREATE TABLE ledger_entries (
            LIKE ledger_entries_old INCLUDING DEFAULTS,
            CONSTRAINT ledger_entries_pkey PRIMARY KEY (id, created_at),
            {_CONSTRAINTS}
        ) PARTITION BY RANGE (created_at)
        """
    )
    _create_partitions()
    _move_rows_and_drop_old()


def downgrade() -> None:
    _set_aside_current_table()
    op.execute(
        f"""
        CREATE TABLE ledger_entries (
            LIKE ledger_entries_old INCLUDING DEFAULTS,
            CONSTRAINT ledger_entries_pkey PRIMARY KEY (id),
            {_CONSTRAINTS}
        )
        """
    )
    _move_rows_and_drop_old()


def _set_aside_current_table() -> None:
    op.execute("ALTER TABLE ledger_entries RENAME TO ledger_entries_old")
    # Index names are unique per schema, so free this one for the new table.
    op.execute(
        "ALTER TABLE ledger_entries_old "
        "RENAME CONSTRAINT ledger_entries_pkey TO ledger_entries_old_pkey"
    )


def _create_partitions() -> None:
    """One partition per month, from the oldest entry to a year ahead, plus a
    DEFAULT so that a write never fails just because its month is missing."""
    oldest = op.get_bind().scalar(sa.text("SELECT min(created_at) FROM ledger_entries_old"))
    today = datetime.now(tz=UTC).date()
    month = (oldest.astimezone(UTC).date() if oldest else today).replace(day=1)
    last = _add_months(today.replace(day=1), _MONTHS_AHEAD)
    while month <= last:
        following = _add_months(month, 1)
        op.execute(
            f"CREATE TABLE ledger_entries_y{month:%Y}m{month:%m} PARTITION OF ledger_entries "
            f"FOR VALUES FROM ('{month} 00:00+00') TO ('{following} 00:00+00')"
        )
        month = following
    op.execute("CREATE TABLE ledger_entries_default PARTITION OF ledger_entries DEFAULT")


def _move_rows_and_drop_old() -> None:
    op.execute("INSERT INTO ledger_entries SELECT * FROM ledger_entries_old")
    # Money records: prove every row arrived unchanged before dropping anything.
    op.execute(
        """
        DO $$ BEGIN
            IF (SELECT count(*) FROM ledger_entries_old)
                   <> (SELECT count(*) FROM ledger_entries)
               OR EXISTS (SELECT * FROM ledger_entries_old
                          EXCEPT SELECT * FROM ledger_entries)
            THEN
                RAISE EXCEPTION 'ledger copy does not match the original';
            END IF;
        END $$
        """
    )
    op.execute("DROP TABLE ledger_entries_old")
    for column in _INDEXED_COLUMNS:
        op.create_index(f"ix_ledger_entries_{column}", "ledger_entries", [column])
    # Autovacuum never analyzes a partitioned parent, so do it once here.
    op.execute("ANALYZE ledger_entries")


def _add_months(month: date, months: int) -> date:
    years, month_index = divmod(month.month - 1 + months, 12)
    return date(month.year + years, month_index + 1, 1)
