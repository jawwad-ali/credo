"""Account and AccountBalance ORM models.

An **account** is a party or bucket in the double-entry system. Every ledger
entry debits or credits exactly one account. Three system accounts (cash, fees,
suspense) are seeded by the initial migration; merchants and customers are the
other parties. A fourth system account, Stripe processing fees, is added later.

An **account_balance** is a running total per account, updated in the SAME
transaction as the entries (Part 3). It is always re-derivable by summing the
entries, which the tests assert.
"""

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import BigInteger, DateTime, Enum, ForeignKey, String, Uuid, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class AccountType(StrEnum):
    """What kind of party/bucket an account represents."""

    customer = "customer"  # the payer
    merchant = "merchant"  # we owe them the net (a liability)
    fees = "fees"  # fee accounts: our fee revenue, and the fees Stripe charges us
    cash = "cash"  # money the platform holds (an asset)
    suspense = "suspense"  # clearing/holding for in-flight or unreconciled amounts


class Account(Base):
    __tablename__ = "accounts"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(255))
    type: Mapped[AccountType] = mapped_column(Enum(AccountType, name="account_type"))
    currency: Mapped[str] = mapped_column(String(3))  # ISO 4217, e.g. "USD"
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )


class AccountBalance(Base):
    __tablename__ = "account_balances"

    account_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("accounts.id"),
        primary_key=True,
    )
    # Debit-positive convention: balance_minor == sum(debits) - sum(credits).
    # So a debit-normal account (cash) trends positive; a credit-normal account
    # (merchant payable, fees) trends negative. Stored as an integer minor unit.
    balance_minor: Mapped[int] = mapped_column(
        BigInteger,
        default=0,
        server_default=text("0"),
    )
    currency: Mapped[str] = mapped_column(String(3))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )
