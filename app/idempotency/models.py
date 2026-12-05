"""IdempotencyKey ORM model (spec section 9).

When a client sends a write with an `Idempotency-Key`, we store the key, a
fingerprint of the request, and the response we produced. On a replay:
  - same key + same fingerprint -> return the stored response, do NOT reprocess
  - same key + different fingerprint -> 409 Conflict (key reused for a new request)
The row expires (~24h) so keys can eventually be reused. The logic lives in
Part 4; this is just the table.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Integer, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class IdempotencyKey(Base):
    __tablename__ = "idempotency_keys"

    key: Mapped[str] = mapped_column(String(255), primary_key=True)
    # SHA-256 hex of method + path + body: identifies "the same request".
    request_fingerprint: Mapped[str] = mapped_column(String(64))
    response_status: Mapped[int] = mapped_column(Integer)
    response_body: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
