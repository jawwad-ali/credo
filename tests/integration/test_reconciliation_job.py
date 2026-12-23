"""Phase 5 acceptance: a manually altered amount is detected and recorded.

Runs the job's own entry function, which opens its own database connection, the
way the scheduled process does. Only Stripe is faked.
"""

from datetime import UTC, date, datetime

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.accounts.constants import DEMO_CUSTOMER_ACCOUNT_ID, DEMO_MERCHANT_ACCOUNT_ID
from app.core.config import Settings
from app.ledger.service import LedgerService
from app.payments.models import Payment, PaymentStatus
from app.payments.postings import build_capture_postings
from app.payments.stripe_gateway import PaymentIntentSummary
from app.reconciliation.job import run_job
from app.reconciliation.models import BreakKind, ReconciliationBreak

_DAY = date(2026, 12, 5)
_NOON = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)


class _FakeStripe:
    async def list_payment_intents(
        self, *, created_from: datetime, created_to: datetime
    ) -> list[PaymentIntentSummary]:
        return [PaymentIntentSummary("pi_1", "succeeded", 1000, "USD", _NOON, {})]


async def test_manually_altered_amount_is_recorded(
    session: AsyncSession, postgres_url: str
) -> None:
    payment = Payment(
        amount_minor=1000,
        currency="USD",
        customer_account_id=DEMO_CUSTOMER_ACCOUNT_ID,
        status=PaymentStatus.succeeded,
        stripe_payment_intent_id="pi_1",
        created_at=_NOON,
    )
    session.add(payment)
    await session.flush()
    await LedgerService(session).post_transaction(
        build_capture_postings(1000, "USD", DEMO_MERCHANT_ACCOUNT_ID), payment_id=payment.id
    )
    await session.commit()
    settings = Settings(database_url=postgres_url)

    assert await run_job(settings, _DAY, _FakeStripe()) == []  # clean before tampering

    # Someone edits the ledger by hand, behind the application's back.
    await session.execute(
        text("UPDATE ledger_entries SET amount_minor = 1500 WHERE direction = 'debit'")
    )
    await session.commit()

    assert len(await run_job(settings, _DAY, _FakeStripe())) == 1
    found = (await session.execute(select(ReconciliationBreak))).scalar_one()
    assert found.kind is BreakKind.amount_mismatch
    assert found.payment_id == payment.id
    assert found.details["ours"]["amount_minor"] == 1500
    assert found.details["provider"]["amount_minor"] == 1000
