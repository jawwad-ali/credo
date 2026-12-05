"""Unit tests for the Stripe gateway's webhook signature verification.

Pure crypto, no network and no DB: we sign a payload exactly the way Stripe does
(HMAC-SHA256 over "<timestamp>.<payload>") and check the gateway accepts a valid
signature and rejects a forged or tampered one.
"""

import hashlib
import hmac
import json
import time

import pytest
import stripe

from app.core.config import Settings
from app.payments.stripe_gateway import StripeGateway

_WEBHOOK_SECRET = "whsec_test_secret"


def _sign(payload: bytes, secret: str) -> str:
    timestamp = int(time.time())
    signed_payload = f"{timestamp}.{payload.decode()}".encode()
    signature = hmac.new(secret.encode(), signed_payload, hashlib.sha256).hexdigest()
    return f"t={timestamp},v1={signature}"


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
    with pytest.raises(stripe.SignatureVerificationError):
        _gateway().construct_event(payload, header)


def test_tampered_payload_is_rejected() -> None:
    payload = json.dumps({"id": "evt_3", "type": "payment_intent.succeeded"}).encode()
    header = _sign(payload, _WEBHOOK_SECRET)  # sign the original
    tampered = json.dumps({"id": "evt_3", "type": "payment_intent.payment_failed"}).encode()
    with pytest.raises(stripe.SignatureVerificationError):
        _gateway().construct_event(tampered, header)  # verify the altered body
