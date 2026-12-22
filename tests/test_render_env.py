"""The servers' .env builder: right settings for each tier, and no bad secret gets through."""

import importlib.util
import json
from pathlib import Path
from types import ModuleType

import pytest


def _load() -> ModuleType:
    path = Path(__file__).resolve().parents[1] / "infra" / "main" / "server" / "render_env.py"
    spec = importlib.util.spec_from_file_location("render_env", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


render_env = _load()

_HASH = "scrypt:65536:8:2:c2FsdHNhbHRzYWx0c2FsdA:a2V5a2V5a2V5a2V5a2V5a2V5a2V5a2V5"


def _params(values: dict[str, str], prefix: str) -> str:
    listed = [{"Name": f"{prefix}{name}", "Value": value} for name, value in values.items()]
    return json.dumps({"Parameters": listed})


def _web(**changes: str) -> dict[str, str]:
    params = {
        "api_key": "k" * 43,
        "dashboard_password_hash": _HASH,
        "session_password": "s" * 48,
        "stripe_publishable_key": "pk_test_abc",
    }
    params.update(changes)
    return {
        "SSM_PARAMS_JSON": _params(params, "/credo/web/"),
        "CREDO_IMAGE": "registry/credo-web:abc",
        "AWS_REGION": "eu-north-1",
        "LOG_GROUP": "/credo/web",
        "APP_ORIGIN": "http://10.20.20.10",
    }


def _app(stripe_key: str = "sk_test_abc", db_login: str = "p#w?d") -> dict[str, str]:
    params = {"stripe_secret_key": stripe_key, "api_key_hash": "a" * 64}
    return {
        "SSM_PARAMS_JSON": _params(params, "/credo/"),
        "DB_SECRET_JSON": json.dumps({"username": "credo_admin", "password": db_login}),
        "DB_HOST": "db.internal",
        "DB_NAME": "credo",
        "CREDO_IMAGE": "registry/credo:abc",
        "AWS_REGION": "eu-north-1",
        "LOG_GROUP": "/credo/app",
    }


def test_web_server_gets_what_the_dashboard_needs() -> None:
    env = render_env.build_web_env(_web())

    assert env["CREDO_API_URL"] == env["APP_ORIGIN"] == "http://10.20.20.10"
    assert env["CREDO_API_KEY"] == "k" * 43
    assert env["DASHBOARD_PASSWORD_HASH"] == _HASH


def test_web_server_gets_no_database_or_stripe_secret() -> None:
    env = render_env.build_web_env(_web())

    assert not {"DATABASE_URL", "STRIPE_SECRET_KEY", "STRIPE_WEBHOOK_SECRET"} & env.keys()


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("stripe_publishable_key", "pk_live_abc"),
        ("dashboard_password_hash", "the password itself"),
        ("session_password", "short"),
        ("api_key", ""),
    ],
)
def test_web_server_refuses_a_bad_setting(name: str, value: str) -> None:
    with pytest.raises(SystemExit):
        render_env.build_web_env(_web(**{name: value}))


def test_app_server_refuses_a_live_stripe_key() -> None:
    with pytest.raises(SystemExit):
        render_env.build_env(_app(stripe_key="sk_live_abc"))


def test_app_server_encodes_the_database_password() -> None:
    env = render_env.build_env(_app())

    assert env["DATABASE_URL"] == (
        "postgresql+asyncpg://credo_admin:p%23w%3Fd@db.internal:5432/credo?ssl=require"
    )
    assert env["APP_ENV"] == "production"
