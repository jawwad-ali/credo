"""Keep monthly partitions of ledger_entries created ahead of time.

Run ``python -m app.ledger.partitions`` on a schedule (monthly is plenty, since it
keeps a year ready). It is safe to run any number of times.

An entry whose month has no partition still gets saved, in
``ledger_entries_default``. The job warns about such rows; creating that month then
fails until they are moved by hand.
"""

import asyncio
import logging
from datetime import UTC, date, datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, create_async_engine

from app.core.config import Settings, get_settings
from app.core.logging import configure_logging

_MONTHS_AHEAD = 12

logger = logging.getLogger(__name__)


def _add_months(month: date, months: int) -> date:
    years, month_index = divmod(month.month - 1 + months, 12)
    return date(month.year + years, month_index + 1, 1)


async def ensure_ledger_partitions(
    connection: AsyncConnection, *, today: date, months_ahead: int = _MONTHS_AHEAD
) -> list[str]:
    """Create any missing month from ``today`` onwards; return the new table names."""
    new_partitions: list[str] = []
    for offset in range(months_ahead + 1):
        month = _add_months(today.replace(day=1), offset)
        name = f"ledger_entries_y{month:%Y}m{month:%m}"
        exists = await connection.scalar(
            text("SELECT to_regclass(:name) IS NOT NULL"), {"name": name}
        )
        if exists:
            continue
        # DDL takes no bound parameters; every value here is built from a date.
        await connection.execute(
            text(
                f"CREATE TABLE {name} PARTITION OF ledger_entries FOR VALUES "
                f"FROM ('{month} 00:00+00') TO ('{_add_months(month, 1)} 00:00+00')"
            )
        )
        new_partitions.append(name)
    return new_partitions


async def run(settings: Settings) -> None:
    engine = create_async_engine(settings.database_url)
    try:
        async with engine.begin() as connection:
            new_partitions = await ensure_ledger_partitions(
                connection, today=datetime.now(tz=UTC).date()
            )
            stray_rows = await connection.scalar(
                text("SELECT count(*) FROM ledger_entries_default")
            )
    finally:
        await engine.dispose()
    logger.info("ledger_partitions_ready", extra={"new_partitions": new_partitions})
    if stray_rows:
        logger.warning("ledger_rows_outside_monthly_partitions", extra={"rows": stray_rows})


def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    asyncio.run(run(settings))


if __name__ == "__main__":
    main()
