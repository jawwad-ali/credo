"""LedgerEntry ORM model — the immutable heart of the system.

Each entry is one leg of a transaction: it debits OR credits exactly one account
for a positive integer amount. Entries that belong together share a
`transaction_id`, and for every transaction_id the sum of debit amounts must
equal the sum of credit amounts (the balance invariant, asserted in tests).

IMMUTABLE: entries are only ever inserted, never updated or deleted. A mistake
is fixed by posting a new, reversing transaction — so the ledger is a complete,
append-only history. (Enforced by convention in Part 1; a DB trigger can harden
it later.)

PARTITIONED by month on ``created_at`` (migration 0008). In the database the
primary key is (id, created_at), as Postgres requires; the ORM keeps ``id`` alone
as the identity, which is enough because ids are random UUIDs.
"""

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    String,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class LedgerDirection(StrEnum):
    debit = "debit"
    credit = "credit"


class LedgerEntry(Base):
    __tablename__ = "ledger_entries"
    __table_args__ = (CheckConstraint("amount_minor > 0", name="ck_ledger_amount_positive"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    # Groups the legs of one transaction (e.g. the debit + two credits of a capture).
    transaction_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    account_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("accounts.id"),
        index=True,
    )
    direction: Mapped[LedgerDirection] = mapped_column(
        Enum(LedgerDirection, name="ledger_direction"),
    )
    amount_minor: Mapped[int] = mapped_column(BigInteger)  # always positive; sign is the direction
    currency: Mapped[str] = mapped_column(String(3))
    payment_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid,
        ForeignKey("payments.id"),
        nullable=True,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
