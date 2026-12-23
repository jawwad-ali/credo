"""Thin, fakeable wrapper around the Stripe SDK (TEST mode only).

All Stripe access goes through this gateway, so the rest of the app never
imports ``stripe`` directly and tests can inject a fake with no network calls.
The Stripe SDK is synchronous, so network calls run in a worker thread
(`run_in_threadpool`) to avoid blocking the async event loop.

Security: this app never sees card numbers (Stripe does), and webhook payloads
are only trusted after their signature is verified here.
"""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Any, Protocol

import stripe
from fastapi import Depends
from starlette.concurrency import run_in_threadpool

from app.core.config import Settings, get_settings


class WebhookVerificationError(Exception):
    """A Stripe webhook payload failed signature verification (unsigned or forged)."""


# How long one call to Stripe may go unanswered, and how often it is tried again:
# about 20 s at worst, so the API still answers before Nginx gives up at 30 s. The
# library's own defaults (80 s, two retries) add up to four minutes. A retry carries
# the same idempotency key, so it cannot do the work twice.
_TIMEOUT_SECONDS = 10
_RETRIES = 1
stripe.default_http_client = stripe.RequestsClient(timeout=_TIMEOUT_SECONDS)
stripe.max_network_retries = _RETRIES


class PaymentProviderError(Exception):
    """A call to Stripe failed (network, rate limit, bad key, unknown id)."""


class ProviderRejectedError(Exception):
    """Stripe looked at the request and said no. Sending it again will not help."""


@dataclass(frozen=True)
class RefundResult:
    """What Stripe answers when asked for a refund."""

    id: str
    status: str


@dataclass(frozen=True)
class PaymentIntentResult:
    """The parts of a Stripe PaymentIntent the app stores/returns."""

    id: str
    client_secret: str | None
    status: str


@dataclass(frozen=True)
class PaymentFee:
    """What Stripe kept from one succeeded payment."""

    balance_transaction_id: str
    fee_minor: int
    currency: str  # upper-case; the settlement currency


@dataclass(frozen=True)
class PaymentIntentSummary:
    """One PaymentIntent as Stripe reports it, for reconciliation."""

    id: str
    status: str
    amount_minor: int  # what was actually received, once succeeded
    currency: str  # upper-case, like ours (Stripe returns lower-case)
    created: datetime
    metadata: dict[str, str]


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

    async def create_refund(
        self,
        *,
        intent_id: str,
        amount_minor: int,
        idempotency_key: str,
        metadata: dict[str, str],
    ) -> RefundResult: ...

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

        def create() -> stripe.PaymentIntent:
            return stripe.PaymentIntent.create(
                amount=amount_minor,
                currency=currency.lower(),
                metadata=metadata,
                automatic_payment_methods={"enabled": True, "allow_redirects": "never"},
                api_key=self._secret_key,
                idempotency_key=idempotency_key,
            )

        try:
            intent = await run_in_threadpool(create)
        except stripe.InvalidRequestError as exc:  # an amount below Stripe's minimum, say
            raise ProviderRejectedError(exc.user_message or str(exc)) from exc
        except stripe.StripeError as exc:
            # No clear answer: the intent may or may not exist at Stripe.
            raise PaymentProviderError(str(exc)) from exc
        return PaymentIntentResult(
            id=intent.id,
            client_secret=intent.client_secret,
            status=intent.status,
        )

    async def create_refund(
        self,
        *,
        intent_id: str,
        amount_minor: int,
        idempotency_key: str,
        metadata: dict[str, str],
    ) -> RefundResult:
        """Ask Stripe to give money back. The outcome arrives later, by webhook."""

        def create() -> RefundResult:
            refund = stripe.Refund.create(
                payment_intent=intent_id,
                amount=amount_minor,
                metadata=metadata,
                api_key=self._secret_key,
                idempotency_key=idempotency_key,
            )
            return RefundResult(id=refund.id, status=str(refund.status))

        try:
            return await run_in_threadpool(create)
        except stripe.InvalidRequestError as exc:
            raise ProviderRejectedError(exc.user_message or str(exc)) from exc
        except stripe.StripeError as exc:
            # No clear answer: the refund may or may not exist at Stripe.
            raise PaymentProviderError(str(exc)) from exc

    async def list_payment_intents(
        self, *, created_from: datetime, created_to: datetime
    ) -> list[PaymentIntentSummary]:
        """Every PaymentIntent created in [created_from, created_to)."""

        def fetch_all() -> list[dict[str, Any]]:
            page = stripe.PaymentIntent.list(
                created={
                    "gte": int(created_from.timestamp()),
                    "lt": int(created_to.timestamp()),
                },
                limit=100,
                api_key=self._secret_key,
            )
            # auto_paging_iter follows every page; a single page would silently
            # leave payments unchecked on a busy day.
            return [intent.to_dict() for intent in page.auto_paging_iter()]

        return [
            PaymentIntentSummary(
                id=data["id"],
                status=data["status"],
                amount_minor=data["amount_received"]
                if data["status"] == "succeeded"
                else data["amount"],
                currency=data["currency"].upper(),
                created=datetime.fromtimestamp(data["created"], tz=UTC),
                metadata=dict(data["metadata"]),
            )
            for data in await run_in_threadpool(fetch_all)
        ]

    async def get_payment_fee(self, intent_id: str) -> PaymentFee | None:
        """The processing fee of a succeeded PaymentIntent, or None if not known yet.

        With async capture (Stripe's default) the fee is often missing for a short
        while after the payment succeeds, so None means "ask again later".
        """

        def fetch() -> dict[str, Any]:
            intent = stripe.PaymentIntent.retrieve(
                intent_id,
                expand=["latest_charge.balance_transaction"],
                api_key=self._secret_key,
            )
            # The SDK is untyped, so say what to_dict() gives back.
            data: dict[str, Any] = intent.to_dict()
            return data

        try:
            intent = await run_in_threadpool(fetch)
        except stripe.StripeError as exc:
            raise PaymentProviderError(str(exc)) from exc

        charge = intent.get("latest_charge")
        if intent["status"] != "succeeded" or not charge:
            return None
        balance = charge.get("balance_transaction")
        if not balance:
            return None
        return PaymentFee(
            balance_transaction_id=balance["id"],
            fee_minor=balance["fee"],
            currency=balance["currency"].upper(),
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
