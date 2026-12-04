"""FastAPI dependency wiring for the health module.

Builds a ReadinessService with the real dependency checks. Kafka is added here
in Phase 3; for now readiness covers Postgres and Redis.
"""

from app.cache.redis import ping_redis
from app.db.session import ping_database
from app.health.service import ReadinessService


def get_readiness_service() -> ReadinessService:
    return ReadinessService(
        {
            "database": ping_database,
            "redis": ping_redis,
        },
    )
