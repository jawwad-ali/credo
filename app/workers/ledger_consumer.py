"""Ledger worker: consumes payments.events from Kafka and posts the ledger.

Runs as its own process (``python -m app.workers.ledger_consumer``). For each
message it parses the PaymentEvent, hands it to the idempotent LedgerProjector,
and only then commits the Kafka offset — so a crash mid-processing re-delivers the
event rather than skipping it. Delivery is at-least-once; the projector's dedupe
makes the ledger effect exactly-once.
"""

import asyncio

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.consumers.ledger_projector import LEDGER_CONSUMER_GROUP, LedgerProjector
from app.core.config import Settings, get_settings
from app.events.schemas import TOPIC_PAYMENTS, PaymentEvent
from app.messaging.kafka import build_consumer


async def run_consumer(settings: Settings) -> None:
    """Consume events and post the ledger until cancelled (the process entrypoint).

    Not unit-tested directly — the testable logic is LedgerProjector.process; this
    just wires a Kafka consumer + session factory around it.
    """
    engine = create_async_engine(settings.database_url)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    consumer = build_consumer(settings, topic=TOPIC_PAYMENTS, group_id=LEDGER_CONSUMER_GROUP)
    await consumer.start()
    try:
        async for message in consumer:
            event = PaymentEvent.model_validate_json(message.value)
            async with session_factory() as session:
                await LedgerProjector(session).process(event)
            # Commit the offset only after the DB work succeeded.
            await consumer.commit()
    finally:
        await consumer.stop()
        await engine.dispose()


def main() -> None:
    asyncio.run(run_consumer(get_settings()))


if __name__ == "__main__":
    main()
