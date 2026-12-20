"""Well-known IDs for seeded system and demo accounts.

These UUIDs are fixed so application code (Part 3 onward) can reference the
singleton system accounts without a lookup. They are duplicated in the initial
migration on purpose: migrations are frozen history, so they must not import
app code that may change. Keep the two in sync.
"""

import uuid

DEFAULT_CURRENCY = "USD"

# System accounts (seeded).
CASH_ACCOUNT_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")
FEES_ACCOUNT_ID = uuid.UUID("00000000-0000-0000-0000-000000000002")
SUSPENSE_ACCOUNT_ID = uuid.UUID("00000000-0000-0000-0000-000000000003")
# What Stripe keeps from each payment. Seeded by migration 0010.
STRIPE_FEES_ACCOUNT_ID = uuid.UUID("00000000-0000-0000-0000-000000000004")

# Demo accounts for local development / manual testing (seeded).
DEMO_MERCHANT_ACCOUNT_ID = uuid.UUID("00000000-0000-0000-0000-000000000010")
DEMO_CUSTOMER_ACCOUNT_ID = uuid.UUID("00000000-0000-0000-0000-000000000020")
