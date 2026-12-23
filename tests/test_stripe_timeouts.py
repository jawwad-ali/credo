"""The real gateway against a stand-in for Stripe on this machine."""

import json
import socket
import threading
from collections.abc import Iterator
from contextlib import contextmanager

import pytest
import stripe

from app.core.config import Settings
from app.payments.stripe_gateway import (
    PaymentProviderError,
    ProviderRejectedError,
    StripeGateway,
)


@contextmanager
def _stand_in(reply: bytes | None) -> Iterator[list[socket.socket]]:
    """A server that sends ``reply`` to every call, or nothing at all.

    Yields the calls it has received.
    """
    server = socket.create_server(("127.0.0.1", 0))
    calls: list[socket.socket] = []

    def serve() -> None:
        while True:
            try:
                call, _ = server.accept()
            except OSError:
                return  # the test is over
            calls.append(call)
            if reply is not None:
                call.recv(65536)
                call.sendall(reply)

    threading.Thread(target=serve, daemon=True).start()
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(stripe, "api_base", f"http://127.0.0.1:{server.getsockname()[1]}")
        patch.setattr(stripe, "default_http_client", stripe.RequestsClient(timeout=0.3))
        try:
            yield calls
        finally:
            server.close()
            for call in calls:
                call.close()


def _error_reply(status: str, kind: str) -> bytes:
    body = json.dumps({"error": {"type": kind, "message": "No."}}).encode()
    head = (
        f"HTTP/1.1 {status}\r\nContent-Type: application/json\r\n"
        f"Content-Length: {len(body)}\r\nStripe-Should-Retry: false\r\nConnection: close\r\n\r\n"
    )
    return head.encode() + body


async def _create() -> None:
    await StripeGateway(Settings(stripe_secret_key="sk_test_stand_in")).create_payment_intent(
        amount_minor=1500, currency="USD", idempotency_key="key", metadata={}
    )


def test_one_call_waits_ten_seconds_and_is_tried_twice() -> None:
    assert stripe.default_http_client is not None
    assert stripe.default_http_client._timeout == 10
    assert stripe.max_network_retries == 1


async def test_silence_is_given_up_after_the_second_try() -> None:
    with _stand_in(None) as calls, pytest.raises(PaymentProviderError):
        await _create()

    assert len(calls) == 2


async def test_a_refused_request_is_told_apart_from_a_busy_stripe() -> None:
    with (
        _stand_in(_error_reply("400 Bad Request", "invalid_request_error")),
        pytest.raises(ProviderRejectedError),
    ):
        await _create()
    with (
        _stand_in(_error_reply("429 Too Many Requests", "rate_limit_error")),
        pytest.raises(PaymentProviderError),
    ):
        await _create()
