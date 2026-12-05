"""Turn a payment amount into the ledger postings for a capture.

Pure functions (no DB) so the fee math and the double-entry split can be
unit-tested on their own.

Capturing `amount` splits into three legs:

  * Debit  CASH      amount        (the platform received the money)
  * Credit MERCHANT  amount - fee  (the net the platform owes the merchant)
  * Credit FEES      fee           (the platform's cut)

Credits = (amount - fee) + fee = amount = the debit, so the transaction always
balances.
"""

import uuid

from app.accounts.constants import CASH_ACCOUNT_ID, FEES_ACCOUNT_ID
from app.ledger.posting import Posting

# Platform fee in basis points (1 bp = 0.01%). 290 bp = 2.90%.
FEE_BPS = 290
BPS_DIVISOR = 10_000


def calculate_fee(amount_minor: int) -> int:
    """Platform fee for an amount, floored to whole minor units (integer math)."""
    return amount_minor * FEE_BPS // BPS_DIVISOR


def build_capture_postings(
    amount_minor: int,
    currency: str,
    merchant_account_id: uuid.UUID,
) -> list[Posting]:
    """Build the balanced debit/credit legs for capturing `amount_minor`."""
    fee = calculate_fee(amount_minor)
    net = amount_minor - fee
    postings = [
        Posting.debit(CASH_ACCOUNT_ID, amount_minor, currency),
        Posting.credit(merchant_account_id, net, currency),
    ]
    # Skip a zero-value fee leg: a tiny payment can round the fee down to 0, and
    # the ledger rejects any posting whose amount is not strictly positive.
    if fee > 0:
        postings.append(Posting.credit(FEES_ACCOUNT_ID, fee, currency))
    return postings
