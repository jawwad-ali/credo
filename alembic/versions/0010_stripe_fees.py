"""stripe_fees: book what Stripe keeps from each payment

Revision ID: 0010_stripe_fees
Revises: 0009_idempotency_in_progress
Create Date: 2026-12-20

Adds the Stripe processing fees account (with its zero balance) and the
stripe_fees table, one row per payment. Additive only, so the previous version of
the app keeps working against this schema if a deploy is rolled back.

The account id is a frozen copy of app/accounts/constants.py (migrations must not
import app code).
"""

import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0010_stripe_fees"
down_revision: str | None = "0009_idempotency_in_progress"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STRIPE_FEES_ID = uuid.UUID("00000000-0000-0000-0000-000000000004")
CURRENCY = "USD"


def upgrade() -> None:
    op.create_table(
        "stripe_fees",
        sa.Column("payment_id", sa.Uuid(), primary_key=True),
        sa.Column("balance_transaction_id", sa.String(255), nullable=False),
        sa.Column("fee_minor", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("transaction_id", sa.Uuid(), nullable=True),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["payment_id"], ["payments.id"], name="fk_stripe_fees_payment"),
        sa.UniqueConstraint("balance_transaction_id", name="uq_stripe_fees_balance_txn"),
        sa.CheckConstraint("fee_minor >= 0", name="ck_stripe_fees_not_negative"),
    )

    # The enum already exists (created by 0001), so name it without re-creating it.
    account_type = postgresql.ENUM(name="account_type", create_type=False)
    accounts = sa.table(
        "accounts",
        sa.column("id", sa.Uuid()),
        sa.column("name", sa.String()),
        sa.column("type", account_type),
        sa.column("currency", sa.String()),
    )
    op.bulk_insert(
        accounts,
        [
            {
                "id": STRIPE_FEES_ID,
                "name": "Stripe Processing Fees",
                "type": "fees",
                "currency": CURRENCY,
            }
        ],
    )
    balances = sa.table(
        "account_balances",
        sa.column("account_id", sa.Uuid()),
        sa.column("balance_minor", sa.BigInteger()),
        sa.column("currency", sa.String()),
    )
    op.bulk_insert(
        balances,
        [{"account_id": STRIPE_FEES_ID, "balance_minor": 0, "currency": CURRENCY}],
    )


def downgrade() -> None:
    # Fails on purpose if fees were already booked: ledger entries are never deleted.
    op.drop_table("stripe_fees")
    for table, column in (("account_balances", "account_id"), ("accounts", "id")):
        op.execute(
            sa.text(f"DELETE FROM {table} WHERE {column} = :id").bindparams(  # noqa: S608
                sa.bindparam("id", STRIPE_FEES_ID, type_=sa.Uuid())
            )
        )
