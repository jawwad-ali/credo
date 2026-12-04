"""Shared pytest fixtures.

The `client` fixture drives the real ASGI app in-process (no network, no running
server) via httpx's ASGITransport — fast and deterministic for endpoint tests.
"""

from collections.abc import AsyncGenerator

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app


@pytest.fixture
async def client() -> AsyncGenerator[AsyncClient, None]:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as async_client:
        yield async_client
