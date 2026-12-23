"""Turn a payment amount into the ledger postings for a capture.

Pure functions (no DB) so the fee math and the double-entry split can be
unit-tested on their own.

The merchant pays the platform fee: it is taken out of their share. Capturing
`amount` splits into three legs:

  * Debit  CASH      amount        (the platform received the money)
  * Credit MERCHANT  amount - fee  (the net the platform owes the merchant)
  * Credit FEES      fee           (the platform's cut)

Credits = (amount - fee) + fee = amount = the debit, so the transaction always
balances.

Stripe then keeps its own processing fee out of that money. It is only known a
little later, so it is booked as a second transaction:

  * Debit  STRIPE FEES  stripe_fee  (a cost to the platform)
  * Credit CASH         stripe_fee  (that money never reaches us)

After both, CASH equals what Stripe actually pays out.

A refund comes wholly out of the merchant's balance: neither the platform fee nor
Stripe's fee is given back.

  * Debit  MERCHANT  refund        (the merchant owes this much less, or owes us)
  * Credit CASH      refund        (the money went back to the customer)

If the customer's bank later turns the refund down, the same two legs are posted
the other way round. Nothing is ever edited.
"""

import uuid

from app.accounts.constants import CASH_ACCOUNT_ID, FEES_ACCOUNT_ID, STRIPE_FEES_ACCOUNT_ID
from app.ledger.posting import Posting

# Platform fee: 3.90% + 30 cents. It has to cover what Stripe charges the platform
# for a standard card (2.90% + 30 cents); the rest is the platform's margin.
# In basis points (1 bp = 0.01%), so 390 bp = 3.90%.
FEE_BPS = 390
BPS_DIVISOR = 10_000
# In the payment's smallest unit: meant for USD and other two-decimal currencies.
FEE_FIXED_MINOR = 30


def calculate_fee(amount_minor: int) -> int:
    """Platform fee for an amount, in whole minor units (integer math).

    The percentage part is floored. The fee never exceeds the amount itself.
    """
    return min(amount_minor, amount_minor * FEE_BPS // BPS_DIVISOR + FEE_FIXED_MINOR)


def build_capture_postings(
    amount_minor: int,
    currency: str,
    merchant_account_id: uuid.UUID,
) -> list[Posting]:
    """Build the balanced debit/credit legs for capturing `amount_minor`."""
    fee = calculate_fee(amount_minor)
    net = amount_minor - fee
    postings = [Posting.debit(CASH_ACCOUNT_ID, amount_minor, currency)]
    # A payment no bigger than the fixed fee leaves the merchant nothing, and the
    # ledger rejects any posting whose amount is not strictly positive.
    if net > 0:
        postings.append(Posting.credit(merchant_account_id, net, currency))
    postings.append(Posting.credit(FEES_ACCOUNT_ID, fee, currency))
    return postings


def build_stripe_fee_postings(fee_minor: int, currency: str) -> list[Posting]:
    """Build the two legs for the processing fee Stripe kept from a payment."""
    return [
        Posting.debit(STRIPE_FEES_ACCOUNT_ID, fee_minor, currency),
        Posting.credit(CASH_ACCOUNT_ID, fee_minor, currency),
    ]


def build_refund_postings(
    amount_minor: int,
    currency: str,
    merchant_account_id: uuid.UUID,
) -> list[Posting]:
    """Build the two legs for money returned to the customer."""
    return [
        Posting.debit(merchant_account_id, amount_minor, currency),
        Posting.credit(CASH_ACCOUNT_ID, amount_minor, currency),
    ]


def build_refund_reversal_postings(
    amount_minor: int,
    currency: str,
    merchant_account_id: uuid.UUID,
) -> list[Posting]:
    """Build the two legs that undo a refund the customer's bank turned down."""
    return [
        Posting.debit(CASH_ACCOUNT_ID, amount_minor, currency),
        Posting.credit(merchant_account_id, amount_minor, currency),
    ]
