"""Notification service — the one deliberately split-out microservice.

Lives outside the ``app`` monolith on purpose: it has its own Kafka consumer group,
its own table, and its own container, so it scales and fails independently of the
API. It shares only the event contract (``app.events``) and the Kafka/DB helpers —
the kind of thing a real split would publish as a shared library.
"""
