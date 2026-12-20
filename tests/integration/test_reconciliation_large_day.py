"""A busy day must not break reconciliation.

``column IN (...)`` sends one query parameter per value, and asyncpg allows at most
32767 per query. A day with more payments than that has to work too.
"""

import uuid
from datetime import UTC, date, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.ledger.service import LedgerService
from app.payments.stripe_gateway import PaymentIntentSummary
from app.reconciliation.service import ReconciliationService

_MORE_THAN_THE_PARAMETER_LIMIT = 33_000
_NOON = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)


class _BusyStripe:
    async def list_payment_intents(
        self, *, created_from: datetime, created_to: datetime
    ) -> list[PaymentIntentSummary]:
        return [
            PaymentIntentSummary(f"pi_{n}", "succeeded", 1000, "USD", _NOON, {})
            for n in range(_MORE_THAN_THE_PARAMETER_LIMIT)
        ]


async def test_captured_totals_accepts_many_payment_ids(session: AsyncSession) -> None:
    ids = [uuid.uuid4() for _ in range(_MORE_THAN_THE_PARAMETER_LIMIT)]

    assert await LedgerService(session).captured_totals(ids) == {}


async def test_reconciliation_handles_a_busy_day(session: AsyncSession) -> None:
    breaks = await ReconciliationService(session, _BusyStripe()).run(date(2026, 12, 5))

    assert len(breaks) == _MORE_THAN_THE_PARAMETER_LIMIT
