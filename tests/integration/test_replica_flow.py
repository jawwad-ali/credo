"""Reports against a real streaming replica.

The standby runs inside the primary's container on port 5433. Replay can be paused
on it, which makes "the replica is behind" happen on demand.
"""

import os
import subprocess
import sys
from collections.abc import AsyncGenerator, Generator
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from sqlalchemy import make_url, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from testcontainers.community.postgres import PostgresContainer

from app.accounts.constants import DEMO_CUSTOMER_ACCOUNT_ID, DEMO_MERCHANT_ACCOUNT_ID
from app.core.config import Settings
from app.db.replica import report_session
from app.ledger.service import LedgerService
from app.payments.models import Payment, PaymentStatus
from app.payments.postings import build_capture_postings
from app.payments.stripe_gateway import PaymentIntentSummary
from app.reconciliation.job import run_job
from app.reconciliation.models import BreakKind, ReconciliationBreak
from app.reconciliation.service import ReconciliationService

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_NOON = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
_DAY = date(2026, 12, 5)
_START_STANDBY = (
    "pg_basebackup -U test -D /tmp/standby -R -X stream && "
    "pg_ctl -D /tmp/standby -o '-p 5433' -l /tmp/standby.log -w start"
)


@pytest.fixture(scope="module")
def cluster() -> Generator[tuple[str, str], None, None]:
    """A migrated primary and its standby: (primary_url, replica_url)."""
    with PostgresContainer("postgres:16-alpine").with_exposed_ports(5432, 5433) as postgres:
        url = make_url(postgres.get_connection_url()).set(drivername="postgresql+asyncpg")
        primary_url = url.render_as_string(hide_password=False)
        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            check=True,
            env={**os.environ, "DATABASE_URL": primary_url},
            cwd=_PROJECT_ROOT,
        )
        code, output = postgres.get_wrapped_container().exec_run(
            ["sh", "-c", _START_STANDBY], user="postgres"
        )
        assert code == 0, output.decode()
        replica = url.set(port=int(postgres.get_exposed_port(5433)))
        yield primary_url, replica.render_as_string(hide_password=False)


async def _session(url: str) -> AsyncGenerator[AsyncSession, None]:
    engine = create_async_engine(url)
    async with async_sessionmaker(engine, expire_on_commit=False)() as session:
        yield session
    await engine.dispose()


@pytest.fixture
async def primary(cluster: tuple[str, str]) -> AsyncGenerator[AsyncSession, None]:
    async for session in _session(cluster[0]):
        await session.execute(text("TRUNCATE payments, reconciliation_breaks CASCADE"))
        await session.commit()
        yield session


@pytest.fixture
async def paused_replica(
    cluster: tuple[str, str], primary: AsyncSession
) -> AsyncGenerator[AsyncSession, None]:
    """A replica frozen at this moment: later writes do not reach it."""
    # Let the truncate above arrive first.
    async with report_session(primary, cluster[1]) as reader:
        assert reader is not primary
    async for session in _session(cluster[1]):
        await session.execute(text("SELECT pg_wal_replay_pause()"))
        yield session
        await session.execute(text("SELECT pg_wal_replay_resume()"))


async def _add_payment(session: AsyncSession) -> None:
    """A succeeded payment with its ledger entries."""
    payment = Payment(
        amount_minor=1000,
        currency="USD",
        customer_account_id=DEMO_CUSTOMER_ACCOUNT_ID,
        status=PaymentStatus.succeeded,
        stripe_payment_intent_id="pi_1",
        created_at=_NOON,
    )
    session.add(payment)
    await session.flush()
    await LedgerService(session).post_transaction(
        build_capture_postings(1000, "USD", DEMO_MERCHANT_ACCOUNT_ID), payment_id=payment.id
    )
    await session.commit()


class _FakeStripe:
    async def list_payment_intents(
        self, *, created_from: datetime, created_to: datetime
    ) -> list[PaymentIntentSummary]:
        return [PaymentIntentSummary("pi_1", "succeeded", 1000, "USD", _NOON, {})]


async def test_caught_up_replica_serves_the_report(
    cluster: tuple[str, str], primary: AsyncSession
) -> None:
    await _add_payment(primary)

    async with report_session(primary, cluster[1]) as reader:
        assert await reader.scalar(text("SELECT pg_is_in_recovery()")) is True
        assert len((await reader.scalars(select(Payment))).all()) == 1  # nothing missing


async def test_lagging_replica_is_not_used(
    cluster: tuple[str, str], primary: AsyncSession, paused_replica: AsyncSession
) -> None:
    await _add_payment(primary)

    async with report_session(primary, cluster[1], within=0.5) as reader:
        assert reader is primary


async def test_reads_come_from_the_replica_and_results_go_to_the_primary(
    primary: AsyncSession, paused_replica: AsyncSession
) -> None:
    """Also shows the false alarm the catch-up check exists to prevent."""
    await _add_payment(primary)  # the frozen replica never sees it

    service = ReconciliationService(primary, _FakeStripe(), read_session=paused_replica)
    await service.run(_DAY)

    found = (await primary.scalars(select(ReconciliationBreak))).one()
    assert found.kind is BreakKind.missing_in_ledger


async def test_job_with_a_replica_finds_no_false_breaks(
    cluster: tuple[str, str], primary: AsyncSession
) -> None:
    await _add_payment(primary)
    settings = Settings(database_url=cluster[0], database_replica_url=cluster[1])

    assert await run_job(settings, _DAY, _FakeStripe()) == []


@pytest.mark.parametrize(
    "replica_url",
    [
        "",  # not configured
        "postgresql+asyncpg://test:test@127.0.0.1:1/test",  # nothing listening
    ],
)
async def test_without_a_working_replica_the_primary_is_used(
    primary: AsyncSession, replica_url: str
) -> None:
    async with report_session(primary, replica_url) as reader:
        assert reader is primary


async def test_a_server_that_is_not_a_replica_is_not_used(
    cluster: tuple[str, str], primary: AsyncSession
) -> None:
    async with report_session(primary, cluster[0]) as reader:
        assert reader is primary
