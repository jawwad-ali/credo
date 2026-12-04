"""Async database engine, session factory, and FastAPI session dependency.

The engine is created once per process (a connection pool), not per request.
`get_db` yields a short-lived session for a single request/unit of work.
`ping_database` is a cheap liveness probe used by the readiness check.
"""

from collections.abc import AsyncGenerator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import get_settings

_settings = get_settings()

# pool_pre_ping=True: SQLAlchemy checks a connection is alive before handing it
# out, which transparently recovers from DB restarts / dropped connections.
_engine: AsyncEngine = create_async_engine(
    _settings.database_url,
    pool_pre_ping=True,
    future=True,
)

# expire_on_commit=False: attributes stay usable after commit (important for
# async, where a lazy reload after commit would be an un-awaited I/O call).
_session_factory = async_sessionmaker(
    _engine,
    expire_on_commit=False,
    class_=AsyncSession,
)


def get_engine() -> AsyncEngine:
    """Return the process-wide async engine."""
    return _engine


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency: yield a session and always close it afterwards."""
    async with _session_factory() as session:
        yield session


async def ping_database() -> None:
    """Run a trivial query to confirm the database is reachable.

    Raises if the connection cannot be established or the query fails; the
    readiness check turns that into a 'not ready' status.
    """
    async with _engine.connect() as connection:
        await connection.execute(text("SELECT 1"))


async def dispose_engine() -> None:
    """Dispose the engine's connection pool on application shutdown."""
    await _engine.dispose()
