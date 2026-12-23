"""Event contract for the payments event stream (spec section 10).

One Pydantic model, ``PaymentEvent``, is the shape every payments event takes on
the ``payments.events`` topic. The producer (the outbox) builds it, the relay
ships its JSON to Kafka, and consumers parse it back — so this file is the single
source of truth for the wire format. ``event_id`` lets consumers dedupe, and
``version`` lets the shape evolve later without breaking older consumers.
"""

import uuid
from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel

# Kafka topic for all payment lifecycle events (message key = payment_id).
TOPIC_PAYMENTS = "payments.events"
EVENT_VERSION = 1


class PaymentEventType(StrEnum):
    """The payment lifecycle events we publish (spec section 10).

    The member name is our internal handle; the value is the string that travels
    on the wire and is matched by consumers.
    """

    created = "PaymentCreated"
    authorized = "PaymentAuthorized"
    captured = "PaymentCaptured"
    succeeded = "PaymentSucceeded"
    failed = "PaymentFailed"
    refunded = "PaymentRefunded"
    refund_failed = "PaymentRefundFailed"


class PaymentEvent(BaseModel):
    """The payload carried for every payments event.

    For the two refund events ``amount_minor`` is the refund's amount, not the
    payment's.
    """

    event_id: uuid.UUID
    event_type: PaymentEventType
    payment_id: uuid.UUID
    amount_minor: int
    currency: str
    status: str
    occurred_at: datetime
    version: int = EVENT_VERSION
    refund_id: uuid.UUID | None = None
