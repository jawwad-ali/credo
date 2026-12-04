"""Response schemas for the health endpoints."""

from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Liveness response: the process is up and serving."""

    status: str


class DependencyStatus(BaseModel):
    """Readiness status of a single downstream dependency."""

    name: str
    healthy: bool
    detail: str | None = None


class ReadinessResponse(BaseModel):
    """Aggregated readiness: 'ready' only if every dependency is healthy."""

    status: str
    dependencies: list[DependencyStatus]
