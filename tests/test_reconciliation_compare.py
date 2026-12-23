"""Unit tests for the reconciliation rules (no database, no Stripe)."""

import uuid

import pytest

from app.payments.models import PaymentStatus
from app.reconciliation.compare import LedgerRecord, ProviderRecord, find_breaks
from app.reconciliation.models import BreakKind

_PAYMENT_ID = uuid.uuid4()


def _ours(
    status: PaymentStatus = PaymentStatus.succeeded,
    posted: int | None = 1000,
    currency: str = "USD",
    intent_id: str | None = "pi_1",
) -> LedgerRecord:
    return LedgerRecord(_PAYMENT_ID, intent_id, status, currency, posted)


def _theirs(status: str = "succeeded", amount: int = 1000, currency: str = "USD") -> ProviderRecord:
    return ProviderRecord("pi_1", status, amount, currency, _PAYMENT_ID)


@pytest.mark.parametrize(
    ("ours", "theirs"),
    [
        pytest.param(_ours(), _theirs(), id="both-succeeded-same-amount"),
        # Stripe leaves a refunded intent succeeded and its amount as it was.
        pytest.param(_ours(PaymentStatus.refunded), _theirs(), id="refunded-in-full"),
        pytest.param(_ours(PaymentStatus.partially_refunded), _theirs(), id="refunded-in-part"),
        pytest.param(
            _ours(PaymentStatus.failed, None),
            _theirs("requires_payment_method"),
            id="both-say-no-money",
        ),
        pytest.param(_ours(PaymentStatus.created, None), None, id="never-reached-stripe"),
        pytest.param(None, _theirs("canceled"), id="abandoned-intent-we-lack"),
    ],
)
def test_agreement_is_not_a_break(ours: LedgerRecord | None, theirs: ProviderRecord | None) -> None:
    assert find_breaks([ours] if ours else [], [theirs] if theirs else []) == []


@pytest.mark.parametrize(
    ("ours", "theirs", "expected"),
    [
        pytest.param(None, _theirs(), BreakKind.missing_in_ledger, id="no-payment-here"),
        pytest.param(
            _ours(PaymentStatus.created, None),
            _theirs(),
            BreakKind.missing_in_ledger,
            id="webhook-never-arrived",
        ),
        pytest.param(
            _ours(posted=None), _theirs(), BreakKind.missing_in_ledger, id="worker-never-posted"
        ),
        pytest.param(_ours(), None, BreakKind.missing_in_provider, id="stripe-has-nothing"),
        pytest.param(_ours(intent_id=None), None, BreakKind.missing_in_provider, id="no-intent-id"),
        pytest.param(
            _ours(PaymentStatus.refunded, None),
            None,
            BreakKind.missing_in_provider,
            id="refunded-here-unknown-to-stripe",
        ),
        pytest.param(_ours(), _theirs(amount=900), BreakKind.amount_mismatch, id="amount"),
        pytest.param(_ours(posted=2000), _theirs(), BreakKind.amount_mismatch, id="double-post"),
        pytest.param(_ours(), _theirs(currency="EUR"), BreakKind.amount_mismatch, id="currency"),
        pytest.param(
            _ours(), _theirs("canceled"), BreakKind.status_mismatch, id="stripe-not-succeeded"
        ),
        pytest.param(
            _ours(PaymentStatus.failed), _theirs(), BreakKind.status_mismatch, id="our-status"
        ),
    ],
)
def test_disagreement_is_classified(
    ours: LedgerRecord | None, theirs: ProviderRecord | None, expected: BreakKind
) -> None:
    [found] = find_breaks([ours] if ours else [], [theirs] if theirs else [])

    assert found.kind is expected
    assert found.payment_id == _PAYMENT_ID


def test_break_details_carry_both_sides() -> None:
    [found] = find_breaks([_ours()], [_theirs(amount=900)])

    assert found.details == {
        "intent_id": "pi_1",
        "ours": {"status": "succeeded", "amount_minor": 1000, "currency": "USD"},
        "provider": {"status": "succeeded", "amount_minor": 900, "currency": "USD"},
    }
