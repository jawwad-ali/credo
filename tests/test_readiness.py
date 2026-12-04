"""Readiness aggregation tests.

These exercise the aggregation logic with fake checks, so no real Postgres or
Redis is needed — the behaviour (ready vs not_ready, per-dependency detail) is
what matters here.
"""

from app.health.service import ReadinessService


async def _ok() -> None:
    return None


async def _fail() -> None:
    raise RuntimeError("connection refused")


async def test_ready_when_all_checks_pass() -> None:
    service = ReadinessService({"database": _ok, "redis": _ok})

    result = await service.check()

    assert result.status == "ready"
    assert all(dep.healthy for dep in result.dependencies)


async def test_not_ready_when_a_check_fails() -> None:
    service = ReadinessService({"database": _ok, "redis": _fail})

    result = await service.check()

    assert result.status == "not_ready"
    redis_dep = next(dep for dep in result.dependencies if dep.name == "redis")
    assert redis_dep.healthy is False
    assert redis_dep.detail == "connection refused"
