"""Unit tests for the Stripe gateway: no network and no DB.

For webhook signatures we sign a payload exactly the way Stripe does (HMAC-SHA256
over "<timestamp>.<payload>") and check the gateway accepts a valid signature and
rejects a forged or tampered one.
"""

import hashlib
import hmac
import json
import time
from datetime import UTC, datetime

import pytest
import stripe

from app.core.config import Settings
from app.payments.stripe_gateway import StripeGateway, WebhookVerificationError

_WEBHOOK_SECRET = "whsec_test_secret"


def _sign(payload: bytes, secret: str) -> str:
    timestamp = int(time.time())
    signed_payload = f"{timestamp}.{payload.decode()}".encode()
    signature = hmac.new(secret.encode(), signed_payload, hashlib.sha256).hexdigest()
    return f"t={timestamp},v1={signature}"


async def test_list_payment_intents_reads_real_sdk_objects(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Builds the SDK's own objects (no network), since they are not plain dicts."""
    intent = {
        "object": "payment_intent",
        "amount": 1000,
        "amount_received": 900,
        "currency": "usd",
        "created": 1_700_000_000,
        "metadata": {"payment_id": "abc"},
    }
    page = stripe.ListObject.construct_from(
        {
            "object": "list",
            "url": "/v1/payment_intents",
            "has_more": False,
            "data": [
                {**intent, "id": "pi_done", "status": "succeeded"},
                {**intent, "id": "pi_open", "status": "processing"},
            ],
        },
        "sk_test_fake",
    )
    monkeypatch.setattr(stripe.PaymentIntent, "list", lambda **_: page)
    start = datetime(2026, 12, 5, tzinfo=UTC)

    done, open_ = await StripeGateway(Settings()).list_payment_intents(
        created_from=start, created_to=start
    )

    assert (done.amount_minor, done.currency, done.metadata) == (900, "USD", {"payment_id": "abc"})
    assert open_.amount_minor == 1000  # nothing received yet: report the requested amount


def _gateway() -> StripeGateway:
    return StripeGateway(Settings(stripe_webhook_secret=_WEBHOOK_SECRET))


def test_valid_signature_is_accepted() -> None:
    payload = json.dumps({"id": "evt_1", "type": "payment_intent.succeeded"}).encode()
    event = _gateway().construct_event(payload, _sign(payload, _WEBHOOK_SECRET))
    assert event["id"] == "evt_1"
    assert event["type"] == "payment_intent.succeeded"


def test_wrong_secret_is_rejected() -> None:
    payload = json.dumps({"id": "evt_2", "type": "payment_intent.succeeded"}).encode()
    header = _sign(payload, "whsec_a_different_secret")
    with pytest.raises(WebhookVerificationError):
        _gateway().construct_event(payload, header)


def test_tampered_payload_is_rejected() -> None:
    payload = json.dumps({"id": "evt_3", "type": "payment_intent.succeeded"}).encode()
    header = _sign(payload, _WEBHOOK_SECRET)  # sign the original
    tampered = json.dumps({"id": "evt_3", "type": "payment_intent.payment_failed"}).encode()
    with pytest.raises(WebhookVerificationError):
        _gateway().construct_event(tampered, header)  # verify the altered body
