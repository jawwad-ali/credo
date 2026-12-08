"""Where reports read from: a Postgres read replica, when it is safe.

A replica is a copy that replays the primary's change log (WAL) and can be a little
behind. For reconciliation, "behind" would look like missing money. So before using
it we note the primary's current position in the log and wait until the replica has
replayed that far. If it cannot, we read from the primary: a slower report beats a
wrong one.
"""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

_CATCH_UP_SECONDS = 30.0
_CONNECT_SECONDS = 5
_POLL_SECONDS = 0.2

logger = logging.getLogger(__name__)


async def _has_caught_up(primary: AsyncSession, replica: AsyncSession, within: float) -> bool:
    target = await primary.scalar(text("SELECT pg_current_wal_lsn()::text"))
    # Two facts, asked together. A freshly started standby can report a NULL replay
    # position until it replays something, so NULL alone does not mean "not a replica".
    status_query = text(
        "SELECT pg_is_in_recovery(), "
        "pg_last_wal_replay_lsn() >= CAST(CAST(:target AS text) AS pg_lsn)"
    )
    loop = asyncio.get_running_loop()
    deadline = loop.time() + within
    while True:
        in_recovery, reached = (await replica.execute(status_query, {"target": target})).one()
        if not in_recovery:
            return False  # a normal server, not a standby: waiting cannot help
        if reached:
            return True
        if loop.time() >= deadline:
            return False
        await asyncio.sleep(_POLL_SECONDS)


@asynccontextmanager
async def report_session(
    primary: AsyncSession, replica_url: str, *, within: float = _CATCH_UP_SECONDS
) -> AsyncIterator[AsyncSession]:
    """Yield the session a report should read from: the replica, else ``primary``."""
    if not replica_url:
        yield primary
        return

    engine = create_async_engine(replica_url, connect_args={"timeout": _CONNECT_SECONDS})
    try:
        async with async_sessionmaker(engine, expire_on_commit=False)() as replica:
            try:
                usable = await _has_caught_up(primary, replica, within)
            except (OSError, SQLAlchemyError):
                logger.warning("replica_unreachable", exc_info=True)
                usable = False
            if usable:
                logger.info("reading_from_replica")
            else:
                logger.warning("reading_from_primary: replica is not usable")
            yield replica if usable else primary
    finally:
        await engine.dispose()
