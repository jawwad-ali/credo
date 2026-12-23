"""Fixtures for integration tests that need a real Postgres.

A single throwaway Postgres container is started once per test session via
Testcontainers; the real Alembic migration creates the schema and seeds the
accounts. Each test then gets a clean slate (mutable tables truncated, balances
reset) and an httpx client whose `get_db` / `get_settings` dependencies point at
the container instead of the app's configured database.

Only tests under tests/integration/ load this conftest, so the plain Phase 0
tests keep running without Docker.
"""

import os
import subprocess
import sys
from collections.abc import AsyncGenerator, Generator
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from redis.asyncio import Redis
from sqlalchemy import make_url, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool
from testcontainers.community.kafka import KafkaContainer
from testcontainers.community.postgres import PostgresContainer
from testcontainers.community.redis import RedisContainer

from app.cache.redis import build_redis, get_redis
from app.core.config import Settings, get_settings
from app.core.security import hash_api_key
from app.db.session import get_db
from app.main import create_app
from app.payments.stripe_gateway import (
    PaymentIntentResult,
    RefundResult,
    StripeGateway,
    get_payment_gateway,
)

_API_KEY = "test-key"
_WEBHOOK_SECRET = "whsec_test_secret"
_PROJECT_ROOT = Path(__file__).resolve().parents[2]


class _FakeStripeGateway(StripeGateway):
    """Test gateway: fakes PaymentIntent creation (no network) while keeping the
    real webhook signature verification (local crypto) inherited from StripeGateway."""

    # Set by a test to make Stripe refuse a request, or not answer at all.
    intent_error: Exception | None = None
    refund_error: Exception | None = None

    async def create_payment_intent(
        self,
        *,
        amount_minor: int,
        currency: str,
        idempotency_key: str,
        metadata: dict[str, str],
    ) -> PaymentIntentResult:
        payment_id = metadata.get("payment_id", "unknown")
        if self.intent_error is not None:
            raise self.intent_error
        return PaymentIntentResult(
            id=f"pi_test_{payment_id}",
            client_secret=f"pi_test_{payment_id}_secret",
            status="requires_payment_method",
        )

    async def create_refund(
        self,
        *,
        intent_id: str,
        amount_minor: int,
        idempotency_key: str,
        metadata: dict[str, str],
    ) -> RefundResult:
        if self.refund_error is not None:
            raise self.refund_error
        return RefundResult(id=f"re_test_{metadata['refund_id']}", status="succeeded")


def _fake_gateway() -> _FakeStripeGateway:
    return _FakeStripeGateway(
        Settings(stripe_webhook_secret=_WEBHOOK_SECRET, stripe_secret_key="sk_test_fake")
    )


@pytest.fixture(scope="session")
def postgres_url() -> Generator[str, None, None]:
    """Start one Postgres container for the session and migrate it once."""
    with PostgresContainer("postgres:16-alpine") as postgres:
        # The container's default URL uses a sync driver; force asyncpg for the app.
        async_url = make_url(postgres.get_connection_url()).set(drivername="postgresql+asyncpg")
        url_str = async_url.render_as_string(hide_password=False)

        # Build the schema + seed accounts by running the real migration.
        env = {**os.environ, "DATABASE_URL": url_str}
        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            check=True,
            env=env,
            cwd=_PROJECT_ROOT,
        )
        yield url_str


@pytest.fixture(scope="session")
def kafka_bootstrap() -> Generator[str, None, None]:
    """Start one Kafka broker for the session — only instantiated when a test asks
    for it, so the non-Kafka integration tests don't pay the startup cost."""
    with KafkaContainer() as kafka:
        yield kafka.get_bootstrap_server()


@pytest.fixture(scope="session")
def redis_url() -> Generator[str, None, None]:
    """Start one throwaway Redis, so tests never touch a Redis on this machine."""
    with RedisContainer("redis:7-alpine") as redis:
        yield f"redis://{redis.get_container_host_ip()}:{redis.get_exposed_port(6379)}/0"


@pytest.fixture
async def redis_client(redis_url: str) -> AsyncGenerator[Redis, None]:
    """An empty Redis for each test."""
    client = build_redis(redis_url)
    await client.flushdb()
    yield client
    await client.aclose()


@pytest.fixture
async def db_engine(postgres_url: str) -> AsyncGenerator[AsyncEngine, None]:
    engine = create_async_engine(postgres_url, poolclass=NullPool)
    yield engine
    await engine.dispose()


@pytest.fixture(autouse=True)
async def _reset_mutable_tables(db_engine: AsyncEngine) -> AsyncGenerator[None, None]:
    """Before each test: clear per-test data but keep the seeded accounts."""
    async with db_engine.begin() as conn:
        await conn.execute(
            text(
                "TRUNCATE ledger_entries, payments, idempotency_keys, outbox, "
                "webhook_events, processed_events, notifications, reconciliation_breaks, "
                "stripe_fees, refunds "
                "RESTART IDENTITY CASCADE"
            )
        )
        await conn.execute(text("UPDATE account_balances SET balance_minor = 0"))
    yield


@pytest.fixture
async def session(db_engine: AsyncEngine) -> AsyncGenerator[AsyncSession, None]:
    factory = async_sessionmaker(db_engine, expire_on_commit=False)
    async with factory() as test_session:
        yield test_session


@pytest.fixture
def gateway() -> _FakeStripeGateway:
    """The fake Stripe the API of one test talks to."""
    return _fake_gateway()


@pytest.fixture
async def api_client(
    db_engine: AsyncEngine, redis_client: Redis, gateway: _FakeStripeGateway
) -> AsyncGenerator[AsyncClient, None]:
    app = create_app()
    factory = async_sessionmaker(db_engine, expire_on_commit=False)

    async def _override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with factory() as request_session:
            yield request_session

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_settings] = lambda: Settings(api_key_hash=hash_api_key(_API_KEY))
    app.dependency_overrides[get_payment_gateway] = lambda: gateway
    app.dependency_overrides[get_redis] = lambda: redis_client

    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport,
        base_url="http://test",
        headers={"Authorization": f"Bearer {_API_KEY}"},
    ) as client:
        yield client
