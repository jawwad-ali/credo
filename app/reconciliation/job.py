"""Daily reconciliation job: check one UTC day, record the breaks, exit.

Run ``python -m app.reconciliation.job`` for yesterday, or add ``--date 2026-12-05``.
The job only knows WHAT to do; something else decides WHEN (cron locally,
EventBridge on AWS in Phase 7), so it runs once and exits instead of looping.

Exit code 0 means the check ran, even if it found breaks. Non-zero means it could
not run, which is what a scheduler should alert on.
"""

import argparse
import asyncio
import logging
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.db.replica import report_session
from app.payments.stripe_gateway import StripeGateway
from app.reconciliation.models import ReconciliationBreak
from app.reconciliation.service import IntentLister, ReconciliationService

logger = logging.getLogger(__name__)


async def run_job(
    settings: Settings, run_date: date, provider: IntentLister
) -> list[ReconciliationBreak]:
    """Reconcile ``run_date``, log each break, and return them."""
    engine = create_async_engine(settings.database_url)
    try:
        async with (
            async_sessionmaker(engine, expire_on_commit=False)() as session,
            report_session(session, settings.database_replica_url) as reader,
        ):
            service = ReconciliationService(session, provider, read_session=reader)
            breaks = await service.run(run_date)
    finally:
        await engine.dispose()

    for found in breaks:
        logger.warning(
            "reconciliation_break",
            extra={
                "run_date": run_date,
                "kind": found.kind.value,
                "payment_id": found.payment_id,
                "details": found.details,
            },
        )
    logger.info("reconciliation_finished", extra={"run_date": run_date, "breaks": len(breaks)})
    return breaks


def main(argv: Sequence[str] | None = None) -> int:
    """Process entrypoint; returns the exit code."""
    today = datetime.now(tz=UTC).date()
    parser = argparse.ArgumentParser(description="Reconcile one UTC day against Stripe.")
    parser.add_argument(
        "--date",
        type=date.fromisoformat,
        # A finished day: today's payments may still be on their way to the ledger.
        default=today - timedelta(days=1),
        help="YYYY-MM-DD (default: yesterday, UTC)",
    )
    run_date: date = parser.parse_args(argv).date
    if run_date > today:
        parser.error(f"{run_date} is in the future")

    settings = get_settings()
    configure_logging(settings.log_level)
    if run_date == today:
        logger.warning("day_not_finished: in-flight payments may show up as breaks")
    try:
        asyncio.run(run_job(settings, run_date, StripeGateway(settings)))
    except Exception:
        # Top of the process: log it as JSON and tell the scheduler it failed.
        logger.exception("reconciliation_failed", extra={"run_date": run_date})
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
