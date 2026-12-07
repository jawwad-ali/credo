"""Notification service process: consumes payments.events and sends receipts.

Runs on its own (``python -m notification_service.worker``). It has its own consumer
group, so Kafka tracks its position separately from the ledger worker's: both get
every event, and if this service is down its events wait for it while payments and
the ledger carry on.

As in the ledger worker, the offset is committed only after the database work
succeeded, so a crash re-delivers the event and ReceiptService dedupes it.
"""

import asyncio

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.events.schemas import TOPIC_PAYMENTS, PaymentEvent
from app.messaging.kafka import build_consumer
from notification_service.service import ReceiptService

NOTIFICATION_CONSUMER_GROUP = "notification-service"


async def run_worker(settings: Settings) -> None:
    """Consume events and send receipts until cancelled."""
    engine = create_async_engine(settings.database_url)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    consumer = build_consumer(settings, topic=TOPIC_PAYMENTS, group_id=NOTIFICATION_CONSUMER_GROUP)
    await consumer.start()
    try:
        async for message in consumer:
            event = PaymentEvent.model_validate_json(message.value)
            async with session_factory() as session:
                await ReceiptService(session).process(event)
            await consumer.commit()
    finally:
        await consumer.stop()
        await engine.dispose()


def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    asyncio.run(run_worker(settings))


if __name__ == "__main__":
    main()
