"""The Lambda function against a real Postgres, with AWS and Stripe stood in for."""

import json
from datetime import UTC, date, datetime
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.payments.stripe_gateway import PaymentIntentSummary
from app.reconciliation.lambda_handler import days_to_check, load_settings, reconcile

_NOON = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
_DAYS = [date(2026, 12, 4), date(2026, 12, 5), date(2026, 12, 6)]


class _Bucket:
    def __init__(self) -> None:
        self.objects: dict[str, dict[str, Any]] = {}

    def put_object(self, *, Bucket: str, Key: str, Body: bytes, ContentType: str) -> None:
        self.objects[Key] = json.loads(Body)


class _Stripe:
    """Knows one paid intent that the ledger has never heard of."""

    def __init__(self, broken_on: date | None = None) -> None:
        self.broken_on = broken_on

    async def list_payment_intents(
        self, *, created_from: datetime, created_to: datetime
    ) -> list[PaymentIntentSummary]:
        # The window starts an hour before the day it is for.
        if self.broken_on and (self.broken_on - created_from.date()).days == 1:
            raise RuntimeError("stripe is down")
        intent = PaymentIntentSummary("pi_unknown", "succeeded", 1000, "USD", _NOON, {})
        return [intent] if created_from <= _NOON < created_to else []


def test_the_schedule_checks_the_three_days_before_it_was_due() -> None:
    # A retry that runs two days late still checks the days it was meant to.
    late = datetime(2026, 12, 9, tzinfo=UTC)
    assert days_to_check({"scheduled_time": "2026-12-07T02:00:00Z"}, late) == _DAYS
    assert days_to_check({}, datetime(2026, 12, 7, 9, tzinfo=UTC)) == _DAYS
    assert days_to_check({"date": "2026-12-05"}, late) == [date(2026, 12, 5)]


async def test_each_day_gets_its_report(session: AsyncSession, postgres_url: str) -> None:
    bucket = _Bucket()
    settings = Settings(database_url=postgres_url)

    found = await reconcile(_DAYS, settings, _Stripe(), bucket, "reports")

    assert found == {"2026-12-04": 0, "2026-12-05": 1, "2026-12-06": 0}
    assert sorted(bucket.objects) == [f"reports/{day.isoformat()}.json" for day in _DAYS]
    report = bucket.objects["reports/2026-12-05.json"]
    assert report["breaks_by_kind"] == {"missing_in_ledger": 1}
    assert report["break_count"] == len(report["breaks"]) == 1


async def test_one_bad_day_does_not_stop_the_others(
    session: AsyncSession, postgres_url: str
) -> None:
    bucket = _Bucket()
    settings = Settings(database_url=postgres_url)

    with pytest.raises(RuntimeError, match="2026-12-04"):
        await reconcile(_DAYS, settings, _Stripe(broken_on=_DAYS[0]), bucket, "reports")

    assert sorted(bucket.objects) == ["reports/2026-12-05.json", "reports/2026-12-06.json"]


class _Ssm:
    def __init__(self, value: str) -> None:
        self.value = value

    def get_parameter(self, *, Name: str, WithDecryption: bool) -> dict[str, Any]:
        assert WithDecryption
        return {"Parameter": {"Value": self.value}}


class _Secrets:
    def get_secret_value(self, *, SecretId: str) -> dict[str, str]:
        return {"SecretString": json.dumps({"username": "admin", "password": "a#b?c/d@e"})}


_ENVIRON = {
    "STRIPE_KEY_PARAMETER": "/credo/stripe_secret_key",
    "DB_SECRET_ARN": "arn:secret",
    "DB_HOST": "db.internal",
    "DB_NAME": "credo",
}


def test_secrets_become_an_encrypted_database_url() -> None:
    settings = load_settings(_ENVIRON, _Ssm("sk_test_x"), _Secrets())

    assert settings.database_url == (
        "postgresql+asyncpg://admin:a%23b%3Fc%2Fd%40e@db.internal:5432/credo?ssl=require"
    )
    assert settings.stripe_secret_key == "sk_test_x"


def test_a_live_stripe_key_is_refused() -> None:
    with pytest.raises(RuntimeError, match="not a TEST key"):
        load_settings(_ENVIRON, _Ssm("sk_live_x"), _Secrets())
