"""Pydantic response models for reading the ledger."""

import uuid
from datetime import datetime

from pydantic import BaseModel

from app.ledger.models import LedgerDirection


class LedgerEntryResponse(BaseModel):
    """One leg of a transaction. Legs sharing a transaction_id balance each other."""

    id: uuid.UUID
    transaction_id: uuid.UUID
    account_id: uuid.UUID
    account_name: str
    direction: LedgerDirection
    amount_minor: int
    currency: str
    created_at: datetime
