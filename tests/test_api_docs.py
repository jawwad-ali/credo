"""The interactive docs are for a developer's machine, not for a server on the internet."""

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import get_settings
from app.main import create_app

_DOC_PATHS = ("/docs", "/redoc", "/openapi.json")


async def _statuses(monkeypatch: pytest.MonkeyPatch, app_env: str) -> dict[str, int]:
    monkeypatch.setenv("APP_ENV", app_env)
    get_settings.cache_clear()
    try:
        transport = ASGITransport(app=create_app())
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            return {
                path: (await client.get(path)).status_code for path in (*_DOC_PATHS, "/healthz")
            }
    finally:
        get_settings.cache_clear()


async def test_production_serves_no_docs_but_stays_up(monkeypatch: pytest.MonkeyPatch) -> None:
    statuses = await _statuses(monkeypatch, "production")

    assert [statuses[path] for path in _DOC_PATHS] == [404, 404, 404]
    assert statuses["/healthz"] == 200


async def test_a_developer_machine_keeps_them(monkeypatch: pytest.MonkeyPatch) -> None:
    statuses = await _statuses(monkeypatch, "local")

    assert [statuses[path] for path in _DOC_PATHS] == [200, 200, 200]
