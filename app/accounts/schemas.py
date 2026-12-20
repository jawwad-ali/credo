"""Pydantic response models for the accounts API."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.accounts.models import AccountType


class BalanceResponse(BaseModel):
    """Current balance of one account."""

    model_config = ConfigDict(from_attributes=True)

    account_id: uuid.UUID
    balance_minor: int
    currency: str
    updated_at: datetime


class AccountResponse(BaseModel):
    """One account with its current balance."""

    id: uuid.UUID
    name: str
    type: AccountType
    currency: str
    balance_minor: int = Field(
        description="Debits minus credits: cash is positive; money owed or earned is negative."
    )
    updated_at: datetime
