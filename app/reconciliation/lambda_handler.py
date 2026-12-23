"""Reconciliation on AWS: EventBridge says when, this does the work, S3 keeps the result.

The event is ``{"scheduled_time": "..."}`` from the schedule, which checks the three
days before that moment, or ``{"date": "2026-12-23"}`` to check one day by hand. The
days come from the event, not the clock, so a retry that runs late still checks the
days it was meant to. Going back three days covers a run that was missed and a payment
that settled after its day was first checked.

Secrets are read on every run and never kept: RDS changes its password every week.
"""

import asyncio
import json
import logging
import os
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Any
from urllib.parse import quote

import boto3

from app.core.config import Settings
from app.core.logging import configure_logging
from app.payments.stripe_gateway import StripeGateway
from app.reconciliation.job import run_job
from app.reconciliation.report import build_report, report_key
from app.reconciliation.service import IntentLister

logger = logging.getLogger(__name__)

DAYS_BACK = 3


def days_to_check(event: Mapping[str, Any], now: datetime) -> list[date]:
    """The days an event asks for, oldest first."""
    if "date" in event:
        return [date.fromisoformat(event["date"])]
    scheduled = event.get("scheduled_time")
    moment = datetime.fromisoformat(scheduled) if scheduled else now
    today = moment.astimezone(UTC).date()
    return [today - timedelta(days=back) for back in range(DAYS_BACK, 0, -1)]


def load_settings(environ: Mapping[str, str], ssm: Any, secrets: Any) -> Settings:
    """Settings for one run, with the secrets fetched now."""
    stripe_key = ssm.get_parameter(Name=environ["STRIPE_KEY_PARAMETER"], WithDecryption=True)[
        "Parameter"
    ]["Value"]
    if not stripe_key.startswith("sk_test_"):
        raise RuntimeError("the Stripe key is not a TEST key; refusing to run")
    secret = json.loads(secrets.get_secret_value(SecretId=environ["DB_SECRET_ARN"])["SecretString"])
    user, password = (quote(secret[name], safe="") for name in ("username", "password"))
    return Settings(
        database_url=(
            f"postgresql+asyncpg://{user}:{password}@{environ['DB_HOST']}:5432/"
            f"{environ['DB_NAME']}?ssl=require"
        ),
        database_replica_url="",
        stripe_secret_key=stripe_key,
    )


async def reconcile(
    days: Sequence[date], settings: Settings, provider: IntentLister, s3: Any, bucket: str
) -> dict[str, int]:
    """Check each day and file its report; returns the number of breaks per day.

    A day that fails does not stop the others, but the run still ends in an error, so
    it is retried and alarmed on. Checking a day twice is safe.
    """
    found: dict[str, int] = {}
    failed: list[str] = []
    for day in days:
        try:
            breaks = await run_job(settings, day, provider)
            report = build_report(day, breaks, datetime.now(tz=UTC))
            await asyncio.to_thread(
                s3.put_object,
                Bucket=bucket,
                Key=report_key(day),
                Body=report.encode(),
                ContentType="application/json",
            )
        except Exception:
            logger.exception("reconciliation_failed", extra={"run_date": day})
            failed.append(day.isoformat())
        else:
            found[day.isoformat()] = len(breaks)
    if failed:
        raise RuntimeError(f"reconciliation failed for {', '.join(failed)}")
    return found


def handler(event: dict[str, Any], context: object) -> dict[str, int]:
    """The function Lambda calls. An exception marks the run as failed."""
    configure_logging(os.environ.get("LOG_LEVEL", "INFO"))
    settings = load_settings(os.environ, boto3.client("ssm"), boto3.client("secretsmanager"))
    return asyncio.run(
        reconcile(
            days_to_check(event, datetime.now(tz=UTC)),
            settings,
            StripeGateway(settings),
            boto3.client("s3"),
            os.environ["REPORTS_BUCKET"],
        )
    )
