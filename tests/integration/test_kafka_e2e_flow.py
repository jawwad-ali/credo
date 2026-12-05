"""End-to-end tests for the Phase 3 event pipeline, against a REAL Kafka + Postgres.

These are the Phase 3 acceptance tests. Unlike the earlier parts (which faked the
broker), here a Testcontainers Kafka carries the events for real:

  payment succeeds -> webhook writes outbox -> relay publishes to Kafka
    -> ledger-worker consumes from Kafka -> ledger posted.

They prove the two things the outbox pattern exists for:
  1. Outbox proven: the event survives in the outbox even if nothing publishes it
     right away (the "crash before publish" gap), and is published later.
  2. Replay safety: the SAME event delivered twice posts the ledger only once.
"""

import hashlib
import hmac
import json
import time
import uuid
from datetime import UTC, datetime
from typing import Any

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.accounts.constants import (
    CASH_ACCOUNT_ID,
    DEMO_CUSTOMER_ACCOUNT_ID,
    DEMO_MERCHANT_ACCOUNT_ID,
    FEES_ACCOUNT_ID,
)
from app.accounts.models import AccountBalance
from app.consumers.ledger_projector import LedgerProjector
from app.core.config import Settings
from app.events.schemas import TOPIC_PAYMENTS, PaymentEvent, PaymentEventType
from app.ledger.models import LedgerDirection, LedgerEntry
from app.messaging.kafka import build_consumer, build_producer
from app.outbox.models import OutboxEvent
from app.payments.models import Payment, PaymentStatus
from app.workers.relay import RelayService

_WEBHOOK_SECRET = "whsec_test_secret"  # must match the test gateway (see conftest)


def _sign(event: dict[str, Any]) -> tuple[bytes, dict[str, str]]:
    payload = json.dumps(event).encode()
    timestamp = int(time.time())
    signed = f"{timestamp}.{payload.decode()}".encode()
    signature = hmac.new(_WEBHOOK_SECRET.encode(), signed, hashlib.sha256).hexdigest()
    return payload, {"Stripe-Signature": f"t={timestamp},v1={signature}"}


async def _create_succeeded_payment(api_client: AsyncClient, key: str) -> uuid.UUID:
    """Create a payment, then fire a verified succeeded webhook for it."""
    created = await api_client.post(
        "/api/v1/payments",
        json={
            "amount_minor": 1000,
            "currency": "USD",
            "customer_account_id": str(DEMO_CUSTOMER_ACCOUNT_ID),
        },
        headers={"Idempotency-Key": key},
    )
    assert created.status_code == 201
    payment_id = uuid.UUID(created.json()["id"])
    intent_id = created.json()["stripe_payment_intent_id"]

    payload, headers = _sign(
        {
            "id": f"evt_{key}",
            "type": "payment_intent.succeeded",
            "data": {"object": {"id": intent_id, "status": "succeeded"}},
        }
    )
    hook = await api_client.post("/api/v1/webhooks/stripe", content=payload, headers=headers)
    assert hook.status_code == 200
    return payment_id


async def _drain(consumer: Any, *, expected: int, timeout_s: float = 20.0) -> list[Any]:
    """Collect up to `expected` Kafka records, or give up after `timeout_s`."""
    deadline = time.monotonic() + timeout_s
    collected: list[Any] = []
    while len(collected) < expected and time.monotonic() < deadline:
        batch = await consumer.getmany(timeout_ms=1000)
        for records in batch.values():
            collected.extend(records)
    return collected


async def _ledger_entries(session: AsyncSession, payment_id: uuid.UUID) -> list[LedgerEntry]:
    result = await session.execute(select(LedgerEntry).where(LedgerEntry.payment_id == payment_id))
    return list(result.scalars().all())


async def _balance(session: AsyncSession, account_id: uuid.UUID) -> int:
    row = await session.get(AccountBalance, account_id)
    assert row is not None
    return row.balance_minor


async def test_outbox_relay_kafka_consumer_end_to_end(
    api_client: AsyncClient,
    session: AsyncSession,
    db_engine: AsyncEngine,
    kafka_bootstrap: str,
) -> None:
    settings = Settings(kafka_bootstrap_servers=kafka_bootstrap)
    factory = async_sessionmaker(db_engine, expire_on_commit=False)

    payment_id = await _create_succeeded_payment(api_client, "e2e")

    # Outbox proven: the event is safely stored, unpublished, and the ledger is
    # still empty — this is exactly the state if the app crashed before publishing.
    outbox_rows = (
        (await session.execute(select(OutboxEvent).where(OutboxEvent.aggregate_id == payment_id)))
        .scalars()
        .all()
    )
    assert len(outbox_rows) == 1
    assert outbox_rows[0].published_at is None
    assert await _ledger_entries(session, payment_id) == []

    # Later, the relay publishes the stored event to real Kafka.
    producer = build_producer(settings)
    await producer.start()
    try:
        async with factory() as relay_session:
            published = await RelayService(relay_session, producer).publish_batch()
        assert published == 1
    finally:
        await producer.stop()

    # The ledger-worker consumes it from real Kafka and posts the ledger.
    consumer = build_consumer(settings, topic=TOPIC_PAYMENTS, group_id="ledger-e2e-test")
    await consumer.start()
    try:
        messages = await _drain(consumer, expected=1)
        assert len(messages) == 1
        for message in messages:
            event = PaymentEvent.model_validate_json(message.value)
            async with factory() as worker_session:
                await LedgerProjector(worker_session).process(event)
    finally:
        await consumer.stop()

    # The money has now moved — balanced double entry + balances by convention.
    entries = await _ledger_entries(session, payment_id)
    debits = sum(e.amount_minor for e in entries if e.direction is LedgerDirection.debit)
    credits = sum(e.amount_minor for e in entries if e.direction is LedgerDirection.credit)
    assert debits == credits == 1000
    assert await _balance(session, CASH_ACCOUNT_ID) == 1000
    assert await _balance(session, DEMO_MERCHANT_ACCOUNT_ID) == -971
    assert await _balance(session, FEES_ACCOUNT_ID) == -29


async def test_replayed_event_does_not_double_post(
    session: AsyncSession,
    db_engine: AsyncEngine,
    kafka_bootstrap: str,
) -> None:
    settings = Settings(kafka_bootstrap_servers=kafka_bootstrap)
    factory = async_sessionmaker(db_engine, expire_on_commit=False)
    # A dedicated topic keeps this test isolated from the end-to-end one.
    topic = "payments.events.replay-test"

    payment = Payment(
        amount_minor=1000,
        currency="USD",
        customer_account_id=DEMO_CUSTOMER_ACCOUNT_ID,
        status=PaymentStatus.succeeded,
    )
    session.add(payment)
    await session.commit()

    event = PaymentEvent(
        event_id=uuid.uuid4(),
        event_type=PaymentEventType.succeeded,
        payment_id=payment.id,
        amount_minor=1000,
        currency="USD",
        status="succeeded",
        occurred_at=datetime.now(tz=UTC),
    )

    # Publish the SAME event twice (what an at-least-once retry looks like).
    producer = build_producer(settings)
    await producer.start()
    try:
        for _ in range(2):
            await producer.send_and_wait(
                topic,
                value=event.model_dump_json().encode(),
                key=str(payment.id).encode(),
            )
    finally:
        await producer.stop()

    consumer = build_consumer(settings, topic=topic, group_id="ledger-replay-test")
    await consumer.start()
    try:
        messages = await _drain(consumer, expected=2)
        assert len(messages) == 2  # Kafka delivered both copies
        results = []
        for message in messages:
            parsed = PaymentEvent.model_validate_json(message.value)
            async with factory() as worker_session:
                results.append(await LedgerProjector(worker_session).process(parsed))
    finally:
        await consumer.stop()

    # First processed, second recognised as a duplicate -> ledger posted once.
    assert results == ["processed", "duplicate"]
    entries = await _ledger_entries(session, payment.id)
    assert len({e.transaction_id for e in entries}) == 1
    assert await _balance(session, CASH_ACCOUNT_ID) == 1000  # not 2000
