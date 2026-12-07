"""End-to-end test for the notification service, on a real Kafka + Postgres.

Runs the real worker loop (not just ReceiptService) and then shows the fan-out:
another consumer group still receives the same event, so the notification service
reading it takes nothing away from the ledger worker.
"""

import asyncio
import time
import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.events.schemas import TOPIC_PAYMENTS, PaymentEvent, PaymentEventType
from app.messaging.kafka import build_consumer, build_producer
from notification_service.models import Notification
from notification_service.worker import run_worker

_TIMEOUT_SECONDS = 30.0


async def test_worker_sends_receipt_and_other_groups_still_get_the_event(
    session: AsyncSession,
    postgres_url: str,
    kafka_bootstrap: str,
) -> None:
    settings = Settings(database_url=postgres_url, kafka_bootstrap_servers=kafka_bootstrap)
    event = PaymentEvent(
        event_id=uuid.uuid4(),
        event_type=PaymentEventType.succeeded,
        payment_id=uuid.uuid4(),
        amount_minor=1000,
        currency="USD",
        status="succeeded",
        occurred_at=datetime.now(tz=UTC),
    )

    producer = build_producer(settings)
    await producer.start()
    try:
        await producer.send_and_wait(
            TOPIC_PAYMENTS,
            value=event.model_dump_json().encode(),
            key=str(event.payment_id).encode(),
        )
    finally:
        await producer.stop()

    worker = asyncio.create_task(run_worker(settings))
    try:
        stmt = select(Notification).where(Notification.event_id == event.event_id)
        deadline = time.monotonic() + _TIMEOUT_SECONDS
        receipt = None
        while receipt is None and time.monotonic() < deadline:
            if worker.done():
                worker.result()  # surface the worker's crash instead of timing out
            receipt = (await session.execute(stmt)).scalar_one_or_none()
            await asyncio.sleep(0.2)
        assert receipt is not None
    finally:
        worker.cancel()
        await asyncio.gather(worker, return_exceptions=True)

    other = build_consumer(settings, topic=TOPIC_PAYMENTS, group_id=f"other-{uuid.uuid4()}")
    await other.start()
    try:
        seen: set[uuid.UUID] = set()
        deadline = time.monotonic() + _TIMEOUT_SECONDS
        while event.event_id not in seen and time.monotonic() < deadline:
            for records in (await other.getmany(timeout_ms=1000)).values():
                seen.update(PaymentEvent.model_validate_json(r.value).event_id for r in records)
        assert event.event_id in seen
    finally:
        await other.stop()
