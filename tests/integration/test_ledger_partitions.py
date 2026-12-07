"""The partitioned ledger: where rows land, what is still enforced, and that the
migration moves existing entries without changing them."""

import os
import subprocess
import sys
import uuid
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from sqlalchemy import make_url, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine

from app.accounts.constants import DEMO_MERCHANT_ACCOUNT_ID
from app.ledger.partitions import ensure_ledger_partitions
from app.ledger.service import LedgerService
from app.payments.postings import build_capture_postings

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_PARTITION_OF_EACH_ROW = "SELECT DISTINCT tableoid::regclass::text FROM ledger_entries"

_INSERT_ENTRY = """
    INSERT INTO ledger_entries
        (id, transaction_id, account_id, direction, amount_minor, currency,
         payment_id, created_at)
    VALUES (gen_random_uuid(), gen_random_uuid(),
            '00000000-0000-0000-0000-000000000001', 'debit', :amount, 'USD',
            :payment_id, :created_at)
"""


def _entry(
    created_at: datetime, amount: int = 100, payment_id: uuid.UUID | None = None
) -> dict[str, object]:
    return {"amount": amount, "payment_id": payment_id, "created_at": created_at}


async def test_new_entries_land_in_this_months_partition(session: AsyncSession) -> None:
    await LedgerService(session).post_transaction(
        build_capture_postings(1000, "USD", DEMO_MERCHANT_ACCOUNT_ID)
    )

    this_month = f"ledger_entries_y{datetime.now(tz=UTC):%Y}m{datetime.now(tz=UTC):%m}"
    assert list(await session.scalars(text(_PARTITION_OF_EACH_ROW))) == [this_month]


async def test_a_month_without_a_partition_is_still_saved(session: AsyncSession) -> None:
    await session.execute(text(_INSERT_ENTRY), _entry(datetime(2001, 1, 1, tzinfo=UTC)))

    assert list(await session.scalars(text(_PARTITION_OF_EACH_ROW))) == ["ledger_entries_default"]


async def test_foreign_key_to_payments_is_still_enforced(session: AsyncSession) -> None:
    with pytest.raises(IntegrityError, match="fk_ledger_payment"):
        await session.execute(
            text(_INSERT_ENTRY), _entry(datetime.now(tz=UTC), payment_id=uuid.uuid4())
        )


async def test_amount_must_still_be_positive(session: AsyncSession) -> None:
    with pytest.raises(IntegrityError, match="ck_ledger_amount_positive"):
        await session.execute(text(_INSERT_ENTRY), _entry(datetime.now(tz=UTC), amount=0))


async def test_missing_months_are_created_once(db_engine: AsyncEngine) -> None:
    async with db_engine.connect() as connection:
        transaction = await connection.begin()
        first = await ensure_ledger_partitions(connection, today=date(2040, 12, 15), months_ahead=1)
        again = await ensure_ledger_partitions(connection, today=date(2040, 12, 15), months_ahead=1)
        await transaction.rollback()  # leave the shared test database as it was

    assert first == ["ledger_entries_y2040m12", "ledger_entries_y2041m01"]
    assert again == []


def _alembic(url: str, *args: str) -> None:
    subprocess.run(  # noqa: S603 - fixed arguments defined in this file
        [sys.executable, "-m", "alembic", *args],
        check=True,
        env={**os.environ, "DATABASE_URL": url},
        cwd=_PROJECT_ROOT,
    )


async def _all_entries(url: str) -> list[tuple[object, ...]]:
    engine = create_async_engine(url)
    async with engine.connect() as connection:
        rows = await connection.execute(text("SELECT * FROM ledger_entries ORDER BY created_at"))
        found = [tuple(row) for row in rows]
    await engine.dispose()
    return found


async def test_migration_moves_existing_entries_unchanged(postgres_url: str) -> None:
    admin = create_async_engine(postgres_url, isolation_level="AUTOCOMMIT")
    async with admin.connect() as connection:
        await connection.execute(text("CREATE DATABASE migration_check"))
    url = make_url(postgres_url).set(database="migration_check")
    scratch_url = url.render_as_string(hide_password=False)
    try:
        _alembic(scratch_url, "upgrade", "0007_payments_created_at_index")
        engine = create_async_engine(scratch_url)
        async with engine.begin() as connection:
            for month in (1, 6, 11):
                await connection.execute(
                    text(_INSERT_ENTRY), _entry(datetime(2026, month, 1, tzinfo=UTC), amount=month)
                )
        await engine.dispose()
        before = await _all_entries(scratch_url)

        _alembic(scratch_url, "upgrade", "head")
        assert await _all_entries(scratch_url) == before

        _alembic(scratch_url, "downgrade", "0007_payments_created_at_index")
        assert await _all_entries(scratch_url) == before
        assert len(before) == 3
    finally:
        async with admin.connect() as connection:
            await connection.execute(text("DROP DATABASE migration_check WITH (FORCE)"))
        await admin.dispose()
