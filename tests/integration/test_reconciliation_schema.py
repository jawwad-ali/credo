"""The reconciliation_breaks table accepts every break kind, on real Postgres.

This guards against the Python enum and the database enum drifting apart.
"""

from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.reconciliation.models import BreakKind, ReconciliationBreak


async def test_every_break_kind_can_be_stored(session: AsyncSession) -> None:
    session.add_all(
        ReconciliationBreak(run_date=date(2026, 12, 7), kind=kind, details={"note": kind.value})
        for kind in BreakKind
    )
    await session.commit()

    stored = (await session.execute(select(ReconciliationBreak.kind))).scalars().all()

    assert sorted(stored) == sorted(BreakKind)
