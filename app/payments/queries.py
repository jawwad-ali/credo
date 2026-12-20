"""Read side of payments: the list the operator dashboard pages through.

Keyset pagination, not OFFSET: the cursor marks the last row already seen, so a late
page costs the same as the first one, and payments arriving meanwhile do not shift
rows from one page to the next.
"""

import base64
import uuid
from datetime import datetime

from sqlalchemy import select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from app.payments.models import Payment, PaymentStatus

# Where a page stopped: the sort key of its last row.
Position = tuple[datetime, uuid.UUID]


class InvalidCursorError(ValueError):
    """The cursor is not one this API handed out."""


def encode_cursor(position: Position) -> str:
    created_at, payment_id = position
    return base64.urlsafe_b64encode(f"{created_at.isoformat()}|{payment_id}".encode()).decode()


def decode_cursor(cursor: str) -> Position:
    try:
        created_at, payment_id = base64.urlsafe_b64decode(cursor.encode()).decode().split("|")
        position = datetime.fromisoformat(created_at), uuid.UUID(payment_id)
    except ValueError as exc:  # bad base64, text, date or id
        raise InvalidCursorError(cursor) from exc
    if position[0].tzinfo is None:
        raise InvalidCursorError(cursor)
    return position


async def list_payments(
    session: AsyncSession,
    *,
    limit: int,
    status: PaymentStatus | None = None,
    after: Position | None = None,
) -> tuple[list[Payment], str | None]:
    """Newest first: one page, and the cursor for the next (None on the last page)."""
    # The id breaks ties, so payments created at the same instant keep one order.
    stmt = select(Payment).order_by(Payment.created_at.desc(), Payment.id.desc())
    if status is not None:
        stmt = stmt.where(Payment.status == status)
    if after is not None:
        stmt = stmt.where(tuple_(Payment.created_at, Payment.id) < after)
    # One extra row tells us whether another page exists.
    rows = list(await session.scalars(stmt.limit(limit + 1)))
    page = rows[:limit]
    more = len(rows) > limit
    return page, encode_cursor((page[-1].created_at, page[-1].id)) if more else None
