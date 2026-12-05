"""Thin, fakeable wrapper around the Stripe SDK (TEST mode only).

All Stripe access goes through this gateway, so the rest of the app never
imports ``stripe`` directly and tests can inject a fake with no network calls.
The Stripe SDK is synchronous, so network calls run in a worker thread
(`run_in_threadpool`) to avoid blocking the async event loop.

Security: this app never sees card numbers (Stripe does), and webhook payloads
are only trusted after their signature is verified here.
"""

from dataclasses import dataclass
from typing import Annotated, Any, Protocol

import stripe
from fastapi import Depends
from starlette.concurrency import run_in_threadpool

from app.core.config import Settings, get_settings


class WebhookVerificationError(Exception):
    """A Stripe webhook payload failed signature verification (unsigned or forged)."""


@dataclass(frozen=True)
class PaymentIntentResult:
    """The parts of a Stripe PaymentIntent the app stores/returns."""

    id: str
    client_secret: str | None
    status: str


class PaymentGateway(Protocol):
    """The payment-provider surface the app depends on (Stripe or a test fake)."""

    async def create_payment_intent(
        self,
        *,
        amount_minor: int,
        currency: str,
        idempotency_key: str,
        metadata: dict[str, str],
    ) -> PaymentIntentResult: ...

    def construct_event(self, payload: bytes, signature_header: str) -> dict[str, Any]: ...


class StripeGateway:
    """Real gateway backed by the Stripe SDK (test-mode keys)."""

    def __init__(self, settings: Settings) -> None:
        self._secret_key = settings.stripe_secret_key
        self._webhook_secret = settings.stripe_webhook_secret

    async def create_payment_intent(
        self,
        *,
        amount_minor: int,
        currency: str,
        idempotency_key: str,
        metadata: dict[str, str],
    ) -> PaymentIntentResult:
        """Create a PaymentIntent. The `idempotency_key` makes retries safe at Stripe too."""
        intent = await run_in_threadpool(
            lambda: stripe.PaymentIntent.create(
                amount=amount_minor,
                currency=currency.lower(),
                metadata=metadata,
                automatic_payment_methods={"enabled": True, "allow_redirects": "never"},
                api_key=self._secret_key,
                idempotency_key=idempotency_key,
            )
        )
        return PaymentIntentResult(
            id=intent.id,
            client_secret=intent.client_secret,
            status=intent.status,
        )

    def construct_event(self, payload: bytes, signature_header: str) -> dict[str, Any]:
        """Verify the Stripe signature and return the event as a dict.

        Raises WebhookVerificationError if the signature is missing or invalid,
        so an unsigned or forged payload is never trusted or processed.
        """
        try:
            event = stripe.Webhook.construct_event(payload, signature_header, self._webhook_secret)
        except stripe.SignatureVerificationError as exc:
            raise WebhookVerificationError(str(exc)) from exc
        # Stripe's Event object is not a plain mapping in v17; convert explicitly.
        event_data: dict[str, Any] = event.to_dict()
        return event_data


def get_payment_gateway(settings: Annotated[Settings, Depends(get_settings)]) -> StripeGateway:
    """FastAPI dependency: the real Stripe gateway (overridden with a fake in tests)."""
    return StripeGateway(settings)
