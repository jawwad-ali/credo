"""Health endpoints.

- GET /healthz  — liveness. Returns 200 as long as the process is up. A load
  balancer uses this to decide whether to restart the container.
- GET /readyz   — readiness. Returns 200 only when every dependency is
  reachable, otherwise 503, so traffic is not routed to a pod that cannot serve.

These live at the root (not under /api/v1) by convention, so probes do not
depend on the API version.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Response, status

from app.health.dependencies import get_readiness_service
from app.health.schemas import HealthResponse, ReadinessResponse
from app.health.service import ReadinessService

router = APIRouter(tags=["health"])

ReadinessDep = Annotated[ReadinessService, Depends(get_readiness_service)]


@router.get("/healthz", response_model=HealthResponse)
async def healthz() -> HealthResponse:
    return HealthResponse(status="ok")


@router.get("/readyz", response_model=ReadinessResponse)
async def readyz(service: ReadinessDep, response: Response) -> ReadinessResponse:
    result = await service.check()
    if result.status != "ready":
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return result
