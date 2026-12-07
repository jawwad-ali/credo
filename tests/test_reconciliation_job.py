"""Unit tests for the job's command line: which day it checks and its exit code."""

from datetime import UTC, date, datetime, timedelta

import pytest

from app.core.config import Settings
from app.reconciliation import job
from app.reconciliation.service import IntentLister


@pytest.fixture(autouse=True)
def _keep_test_logging(monkeypatch: pytest.MonkeyPatch) -> None:
    # The real one replaces the root log handlers, including pytest's.
    monkeypatch.setattr(job, "configure_logging", lambda _: None)


@pytest.fixture
def checked_days(monkeypatch: pytest.MonkeyPatch) -> list[date]:
    days: list[date] = []

    async def _record(settings: Settings, run_date: date, provider: IntentLister) -> int:
        days.append(run_date)
        return 0

    monkeypatch.setattr(job, "run_job", _record)
    return days


def test_checks_yesterday_by_default(checked_days: list[date]) -> None:
    yesterday = datetime.now(tz=UTC).date() - timedelta(days=1)

    assert job.main([]) == 0
    assert checked_days == [yesterday]


def test_checks_the_requested_day(checked_days: list[date]) -> None:
    assert job.main(["--date", "2026-01-31"]) == 0
    assert checked_days == [date(2026, 1, 31)]


def test_future_day_is_refused(checked_days: list[date]) -> None:
    with pytest.raises(SystemExit):
        job.main(["--date", "2999-01-01"])
    assert checked_days == []


def test_failure_gives_a_non_zero_exit_code(monkeypatch: pytest.MonkeyPatch) -> None:
    async def _fail(settings: Settings, run_date: date, provider: IntentLister) -> int:
        raise RuntimeError("stripe is down")

    monkeypatch.setattr(job, "run_job", _fail)

    assert job.main([]) == 1
