"""Pydantic response models for the accounts API."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class BalanceResponse(BaseModel):
    """Current balance of one account."""

    model_config = ConfigDict(from_attributes=True)

    account_id: uuid.UUID
    balance_minor: int
    currency: str
    updated_at: datetime
