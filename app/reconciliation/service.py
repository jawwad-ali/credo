"""Reconcile one day: fetch both sides, compare, record the breaks.

A "day" is a UTC calendar day of when the payment was created. Our row and Stripe's
intent are created moments apart, so around midnight they can land on different
days; the fetch below allows for that so it is not reported as a break.

Running a date again REPLACES that date's breaks, so retries never pile up
duplicates and a fixed problem disappears. Assumes one run per date at a time.

Known limit: a payment that Stripe completes after its day was checked is only
re-examined if that date is run again.
"""

import uuid
from datetime import UTC, date, datetime, time, timedelta
from typing import Protocol

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

# Not used by name: payments and ledger_entries have foreign keys to accounts, so
# a standalone job process must load the Account model.
from app.accounts import models as _accounts_models  # noqa: F401
from app.db.filters import equals_any
from app.ledger.service import LedgerService
from app.payments.models import Payment
from app.payments.stripe_gateway import PaymentIntentSummary
from app.reconciliation.compare import LedgerRecord, ProviderRecord, find_breaks
from app.reconciliation.models import ReconciliationBreak

_MIDNIGHT_MARGIN = timedelta(hours=1)
# First half of the advisory lock's name; the day is the second half.
_LOCK_SPACE = 724_100


class IntentLister(Protocol):
    """The only thing reconciliation needs from the provider."""

    async def list_payment_intents(
        self, *, created_from: datetime, created_to: datetime
    ) -> list[PaymentIntentSummary]: ...


class ReconciliationService:
    def __init__(
        self,
        session: AsyncSession,
        provider: IntentLister,
        *,
        read_session: AsyncSession | None = None,
    ) -> None:
        """``read_session`` (a replica) serves the reads; results go to ``session``."""
        self._session = session
        self._provider = provider
        self._reads = read_session or session
        self._ledger = LedgerService(self._reads)

    async def run(self, run_date: date) -> list[ReconciliationBreak]:
        """Check one day and return the breaks now stored for it."""
        start = datetime.combine(run_date, time.min, tzinfo=UTC)
        end = start + timedelta(days=1)

        # Fetch from Stripe first: if it fails, nothing stored has been touched.
        intents = await self._provider.list_payment_intents(
            created_from=start - _MIDNIGHT_MARGIN, created_to=end + _MIDNIGHT_MARGIN
        )
        ids_in_day = {i.id for i in intents if start <= i.created < end}

        ours = await self._our_records(start, end, ids_in_day)
        # Neighbouring-day intents count only if they match one of our payments.
        wanted = ids_in_day | {record.intent_id for record in ours}
        theirs = [_to_provider_record(i) for i in intents if i.id in wanted]

        rows = [
            ReconciliationBreak(
                run_date=run_date,
                payment_id=found.payment_id,
                kind=found.kind,
                details=found.details,
            )
            for found in find_breaks(ours, theirs)
        ]
        # One writer per day at a time, until the commit. Two runs at once would each
        # miss the rows the other was adding, and store every break twice.
        await self._session.execute(
            select(func.pg_advisory_xact_lock(_LOCK_SPACE, run_date.toordinal()))
        )
        # Delete and insert commit together, so a reader never sees a half result.
        await self._session.execute(
            delete(ReconciliationBreak).where(ReconciliationBreak.run_date == run_date)
        )
        self._session.add_all(rows)
        await self._session.commit()
        return rows

    async def _our_records(
        self, start: datetime, end: datetime, intent_ids: set[str]
    ) -> list[LedgerRecord]:
        """The day's payments, plus any other payment matching one of ``intent_ids``."""
        # Two queries, not one OR: Postgres answered the OR by reading the whole
        # table, while each half on its own uses an index (perf/index-report.md).
        in_day = select(Payment).where(Payment.created_at >= start, Payment.created_at < end)
        payments = list((await self._reads.execute(in_day)).scalars().all())

        unmatched = intent_ids - {p.stripe_payment_intent_id for p in payments}
        elsewhere = select(Payment).where(equals_any(Payment.stripe_payment_intent_id, unmatched))
        payments += (await self._reads.execute(elsewhere)).scalars().all()

        totals = await self._ledger.captured_totals([p.id for p in payments])
        return [
            LedgerRecord(
                payment_id=p.id,
                intent_id=p.stripe_payment_intent_id,
                status=p.status,
                currency=p.currency,
                ledger_amount_minor=totals.get(p.id),
            )
            for p in payments
        ]


def _to_provider_record(intent: PaymentIntentSummary) -> ProviderRecord:
    return ProviderRecord(
        intent_id=intent.id,
        status=intent.status,
        amount_minor=intent.amount_minor,
        currency=intent.currency,
        payment_id=_parse_uuid(intent.metadata.get("payment_id")),
    )


def _parse_uuid(value: str | None) -> uuid.UUID | None:
    # Metadata is free text on Stripe's side; a bad value must not stop the job.
    try:
        return uuid.UUID(value) if value else None
    except ValueError:
        return None
