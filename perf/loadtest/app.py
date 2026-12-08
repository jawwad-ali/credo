"""The API with Stripe faked, for load testing ONLY.

A load test must not hammer Stripe's servers, so creating a PaymentIntent becomes a
pause about as long as a real Stripe call. Everything else is real, including
webhook signature verification.

Nothing inside ``app/`` can switch this on: only this separate entrypoint does, it
is not copied into the image, and it refuses to start unless APP_ENV=loadtest.
"""

import asyncio
import os

from app.core.config import get_settings
from app.main import create_app
from app.payments.stripe_gateway import PaymentIntentResult, StripeGateway, get_payment_gateway

_LATENCY_SECONDS = int(os.environ.get("FAKE_STRIPE_LATENCY_MS", "300")) / 1000


class FakeStripeGateway(StripeGateway):
    async def create_payment_intent(
        self,
        *,
        amount_minor: int,
        currency: str,
        idempotency_key: str,
        metadata: dict[str, str],
    ) -> PaymentIntentResult:
        await asyncio.sleep(_LATENCY_SECONDS)
        intent_id = f"pi_load_{metadata['payment_id']}"
        return PaymentIntentResult(
            id=intent_id,
            client_secret=f"{intent_id}_secret",
            status="requires_payment_method",
        )


if get_settings().app_env != "loadtest":
    raise RuntimeError("perf.loadtest.app fakes Stripe; it only runs with APP_ENV=loadtest")

app = create_app()
app.dependency_overrides[get_payment_gateway] = lambda: FakeStripeGateway(get_settings())
