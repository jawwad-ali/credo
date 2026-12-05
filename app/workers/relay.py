"""Outbox relay: publishes unpublished outbox rows to Kafka, then marks them published.

The relay is the bridge in the outbox pattern. It polls the outbox for rows that
have not been published, sends each to Kafka (keyed by payment id so one payment's
events keep their order within a partition), and stamps ``published_at`` once the
broker has acked. If it crashes after publishing but before the stamp, the row is
simply re-sent on the next pass — at-least-once delivery, which is exactly why
consumers must dedupe by event id.

Runs as its own process (``python -m app.workers.relay``), separate from the API.
"""

import asyncio
import json
from datetime import UTC, datetime
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import Settings, get_settings
from app.messaging.kafka import build_producer
from app.outbox.models import OutboxEvent

_POLL_INTERVAL_SECONDS = 1.0
_BATCH_LIMIT = 100


class EventPublisher(Protocol):
    """The minimal publisher the relay needs (aiokafka's producer fits this)."""

    async def send_and_wait(self, topic: str, *, value: bytes, key: bytes) -> object: ...


class RelayService:
    """Publishes one batch of unpublished outbox rows per pass."""

    def __init__(self, session: AsyncSession, publisher: EventPublisher) -> None:
        self._session = session
        self._publisher = publisher

    async def publish_batch(self, *, limit: int = _BATCH_LIMIT) -> int:
        """Publish up to ``limit`` unpublished rows, oldest first; return the count."""
        stmt = (
            select(OutboxEvent)
            .where(OutboxEvent.published_at.is_(None))
            .order_by(OutboxEvent.created_at)
            .limit(limit)
            # SKIP LOCKED lets several relay instances share the table safely —
            # each grabs a different slice, so no row is ever published twice.
            .with_for_update(skip_locked=True)
        )
        rows = list((await self._session.execute(stmt)).scalars().all())
        for row in rows:
            # send_and_wait blocks until the broker acks, so we only stamp the row
            # published after Kafka has durably accepted it.
            await self._publisher.send_and_wait(
                row.topic,
                value=json.dumps(row.payload).encode(),
                key=str(row.aggregate_id).encode(),
            )
            row.published_at = datetime.now(tz=UTC)
        await self._session.commit()
        return len(rows)


async def run_relay(settings: Settings) -> None:
    """Run the relay poll loop forever (the process entrypoint).

    Not unit-tested directly — the testable logic is RelayService.publish_batch;
    this just wires a producer + session factory around it and polls.
    """
    engine = create_async_engine(settings.database_url)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    producer = build_producer(settings)
    await producer.start()
    try:
        while True:
            async with session_factory() as session:
                published = await RelayService(session, producer).publish_batch()
            # Nothing to do? Back off briefly. A backlog drains without sleeping.
            if published == 0:
                await asyncio.sleep(_POLL_INTERVAL_SECONDS)
    finally:
        await producer.stop()
        await engine.dispose()


def main() -> None:
    asyncio.run(run_relay(get_settings()))


if __name__ == "__main__":
    main()
