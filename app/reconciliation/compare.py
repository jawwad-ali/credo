"""Compare our records with the provider's and list the disagreements.

Pure functions: no database, no Stripe calls. Fetching the two sides is the
caller's job, so every rule here can be tested with plain values.

The two sides are matched on the Stripe PaymentIntent id. Each side answers "did
money move?": Stripe by the intent being ``succeeded``, we by having ledger entries.
At most one break is reported per payment, the one closest to the money.

A refunded payment still counts as money received: Stripe keeps its intent
``succeeded`` and the amount unchanged, and our capture stays in the ledger beside the
entries that return it. Refunds themselves are not compared with Stripe's yet.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from app.payments.models import MONEY_RECEIVED_STATUSES, PaymentStatus
from app.reconciliation.models import BreakKind

_PROVIDER_SUCCEEDED = "succeeded"


@dataclass(frozen=True)
class LedgerRecord:
    """What we know about one payment."""

    payment_id: uuid.UUID
    intent_id: str | None
    status: PaymentStatus
    currency: str
    ledger_amount_minor: int | None  # None = nothing posted to the ledger


@dataclass(frozen=True)
class ProviderRecord:
    """What Stripe knows about one PaymentIntent."""

    intent_id: str
    status: str
    amount_minor: int
    currency: str
    payment_id: uuid.UUID | None = None  # from the intent's metadata, if present


@dataclass(frozen=True)
class Break:
    kind: BreakKind
    payment_id: uuid.UUID | None
    details: dict[str, Any]  # JSON-safe: stored as-is


def find_breaks(ours: Sequence[LedgerRecord], theirs: Sequence[ProviderRecord]) -> list[Break]:
    """Return every disagreement between the two sides."""
    unmatched = {record.intent_id: record for record in theirs}
    breaks: list[Break] = []

    for record in ours:
        provider = unmatched.pop(record.intent_id, None) if record.intent_id else None
        kind = _classify(record, provider)
        if kind is not None:
            breaks.append(Break(kind, record.payment_id, _details(record, provider)))

    # Left over: intents Stripe has and we don't. Only a successful one matters,
    # because an abandoned or failed attempt moved no money.
    for provider in unmatched.values():
        if provider.status == _PROVIDER_SUCCEEDED:
            breaks.append(
                Break(BreakKind.missing_in_ledger, provider.payment_id, _details(None, provider))
            )

    return breaks


def _classify(ours: LedgerRecord, theirs: ProviderRecord | None) -> BreakKind | None:
    posted = ours.ledger_amount_minor is not None
    we_claim_money = posted or ours.status in MONEY_RECEIVED_STATUSES

    if theirs is None:
        return BreakKind.missing_in_provider if we_claim_money else None
    if theirs.status != _PROVIDER_SUCCEEDED:
        return BreakKind.status_mismatch if we_claim_money else None
    if not posted:
        return BreakKind.missing_in_ledger
    if (ours.ledger_amount_minor, ours.currency) != (theirs.amount_minor, theirs.currency):
        return BreakKind.amount_mismatch
    if ours.status not in MONEY_RECEIVED_STATUSES:
        return BreakKind.status_mismatch
    return None


def _details(ours: LedgerRecord | None, theirs: ProviderRecord | None) -> dict[str, Any]:
    """Both sides' values, so someone can investigate without re-running the job."""
    return {
        "intent_id": ours.intent_id if ours else theirs.intent_id if theirs else None,
        "ours": None
        if ours is None
        else {
            "status": ours.status.value,
            "amount_minor": ours.ledger_amount_minor,
            "currency": ours.currency,
        },
        "provider": None
        if theirs is None
        else {
            "status": theirs.status,
            "amount_minor": theirs.amount_minor,
            "currency": theirs.currency,
        },
    }
