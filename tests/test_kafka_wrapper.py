"""Unit tests for the thin Kafka wrapper (no broker needed).

These only check that the factories build correctly-typed aiokafka objects.
Construction does not open a connection — that happens on start() — so they run
without a running Kafka broker. The real end-to-end pipeline is exercised with a
Testcontainers Kafka later in the phase.
"""

from aiokafka import AIOKafkaConsumer, AIOKafkaProducer

from app.core.config import Settings
from app.events.schemas import TOPIC_PAYMENTS
from app.messaging.kafka import build_consumer, build_producer


async def test_build_producer_returns_producer() -> None:
    producer = build_producer(Settings(kafka_bootstrap_servers="broker:1234"))
    assert isinstance(producer, AIOKafkaProducer)


async def test_build_consumer_returns_consumer() -> None:
    consumer = build_consumer(
        Settings(kafka_bootstrap_servers="broker:1234"),
        topic=TOPIC_PAYMENTS,
        group_id="ledger-worker",
    )
    assert isinstance(consumer, AIOKafkaConsumer)
