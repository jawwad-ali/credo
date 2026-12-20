"""Unit tests for the capture split: the platform fee and the postings. No DB."""

import uuid

import pytest

from app.accounts.constants import CASH_ACCOUNT_ID, FEES_ACCOUNT_ID
from app.ledger.service import validate_postings
from app.payments.postings import build_capture_postings, calculate_fee

_MERCHANT = uuid.uuid4()


@pytest.mark.parametrize(
    ("amount", "fee"),
    [
        (1500, 88),  # 3.9% is 58.5, floored to 58, plus 30
        (10_000, 420),
        (50, 31),  # Stripe's smallest USD charge
        (10, 10),  # never more than the payment itself
    ],
)
def test_platform_fee(amount: int, fee: int) -> None:
    assert calculate_fee(amount) == fee


def test_platform_fee_always_covers_stripes_standard_price() -> None:
    """The business rule: no standard card payment may cost the platform money.

    Stripe's price is 2.9% (rounded to the nearest cent) plus 30 cents.
    """
    losing = [a for a in range(50, 100_001) if calculate_fee(a) < (a * 290 + 5_000) // 10_000 + 30]
    assert losing == []


@pytest.mark.parametrize("amount", [1, 30, 31, 50, 1500, 999_999])
def test_capture_postings_balance(amount: int) -> None:
    postings = build_capture_postings(amount, "USD", _MERCHANT)

    validate_postings(postings)  # balanced, and every leg positive
    by_account = {p.account_id: p.amount_minor for p in postings}
    assert by_account[CASH_ACCOUNT_ID] == amount
    assert by_account.get(_MERCHANT, 0) + by_account[FEES_ACCOUNT_ID] == amount
