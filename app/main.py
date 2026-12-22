"""FastAPI application factory and process lifespan.

Wires the modular monolith together: structured logging, correlation-ID
middleware, the health endpoints, and the (currently empty) /api/v1 router.
Resources that need cleanup (DB engine pool, Redis pool) are released on
shutdown via the lifespan context manager.
"""

import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.v1.router import api_v1_router
from app.cache.redis import close_redis
from app.core.config import get_settings
from app.core.correlation import CorrelationIdMiddleware
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.db.session import dispose_engine
from app.health.router import router as health_router

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
    settings = get_settings()
    logger.info("payments-api starting", extra={"app_env": settings.app_env})
    yield
    logger.info("payments-api shutting down")
    await dispose_engine()
    await close_redis()


def create_app() -> FastAPI:
    settings = get_settings()
    # Configure logging at construction time so even startup logs are JSON.
    configure_logging(settings.log_level)

    # The interactive docs describe every endpoint to anyone who asks. Handy on a laptop,
    # a map for an attacker on a server, so production serves neither them nor the schema.
    public_docs = settings.app_env != "production"

    app = FastAPI(
        title="Credo",
        version="0.1.0",
        description="Production-grade payments API with a double-entry ledger.",
        lifespan=lifespan,
        docs_url="/docs" if public_docs else None,
        redoc_url="/redoc" if public_docs else None,
        openapi_url="/openapi.json" if public_docs else None,
    )

    app.add_middleware(CorrelationIdMiddleware)
    register_exception_handlers(app)

    app.include_router(health_router)
    app.include_router(api_v1_router, prefix="/api/v1")

    return app


app = create_app()
