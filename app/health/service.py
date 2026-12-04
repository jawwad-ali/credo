"""Readiness logic.

Liveness ("am I running?") is trivial. Readiness ("can I serve traffic?")
means every critical dependency is reachable. The service runs each check and
aggregates the results — one failing dependency makes the whole service
'not_ready' so a load balancer / orchestrator stops routing to it.

Kept separate from the router so it is unit-testable with fake checks, no real
Postgres/Redis required.
"""

import logging
from collections.abc import Awaitable, Callable

from app.health.schemas import DependencyStatus, ReadinessResponse

logger = logging.getLogger(__name__)

# A check is any async callable that returns None on success and raises on
# failure (e.g. ping_database, ping_redis).
Check = Callable[[], Awaitable[None]]


class ReadinessService:
    """Runs a named set of dependency checks and aggregates the outcome."""

    def __init__(self, checks: dict[str, Check]) -> None:
        self._checks = checks

    async def check(self) -> ReadinessResponse:
        statuses: list[DependencyStatus] = []
        all_healthy = True

        for name, check in self._checks.items():
            try:
                await check()
                statuses.append(DependencyStatus(name=name, healthy=True))
            except Exception as exc:
                # A readiness probe must REPORT a dependency failure, not crash
                # on it — so a broad catch here is the correct design, and we
                # log the cause and surface it in the response.
                all_healthy = False
                logger.warning("Readiness check failed for %s: %s", name, exc)
                statuses.append(
                    DependencyStatus(name=name, healthy=False, detail=str(exc)),
                )

        return ReadinessResponse(
            status="ready" if all_healthy else "not_ready",
            dependencies=statuses,
        )
