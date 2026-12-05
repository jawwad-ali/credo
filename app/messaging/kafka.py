"""Thin Kafka helpers built on aiokafka.

Two factory functions construct an aiokafka producer / consumer wired to the
configured bootstrap servers, with the few settings that make the
outbox -> Kafka -> consumer pipeline reliable. Callers own the start()/stop()
lifecycle (the relay and the worker processes do that), so these stay plain
factories with no hidden global state.
"""

from aiokafka import AIOKafkaConsumer, AIOKafkaProducer

from app.core.config import Settings


def build_producer(settings: Settings) -> AIOKafkaProducer:
    """Producer for the relay.

    ``acks="all"`` + ``enable_idempotence`` mean a send is only acknowledged once
    the broker has durably stored it and retries won't create duplicates — so the
    relay can safely mark an outbox row published only after a successful send.
    """
    return AIOKafkaProducer(
        bootstrap_servers=settings.kafka_bootstrap_servers,
        acks="all",
        enable_idempotence=True,
    )


def build_consumer(settings: Settings, *, topic: str, group_id: str) -> AIOKafkaConsumer:
    """Consumer for a worker.

    Auto-commit is OFF: a worker commits the offset itself only after its DB work
    succeeds, so a crash mid-processing re-delivers the event rather than losing
    it. Delivery is therefore at-least-once, which is why every consumer must
    dedupe by event id. ``earliest`` means a brand-new group reads history too.
    """
    return AIOKafkaConsumer(
        topic,
        bootstrap_servers=settings.kafka_bootstrap_servers,
        group_id=group_id,
        enable_auto_commit=False,
        auto_offset_reset="earliest",
    )
