"""Correlation ID (request ID) propagation.

Every HTTP request is tagged with a correlation ID: either the inbound
`X-Request-ID` header (so a value set by a load balancer / upstream is kept) or
a freshly generated UUID. The ID is stored in a ContextVar so any log line
emitted while handling the request can include it (see `core.logging`), and it
is echoed back on the response so a client can correlate logs with a request.

Implemented as pure ASGI middleware (not BaseHTTPMiddleware) on purpose: the
ContextVar is set in the *same* task that runs the downstream app, so the value
is reliably visible to the endpoint and to every log call within the request.
"""

import uuid
from contextvars import ContextVar

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

REQUEST_ID_HEADER = "x-request-id"

# Default None so log lines emitted outside any request (startup/shutdown) are
# simply rendered without a correlation_id field rather than failing.
_correlation_id: ContextVar[str | None] = ContextVar("correlation_id", default=None)


def get_correlation_id() -> str | None:
    """Return the correlation ID for the current request context, if any."""
    return _correlation_id.get()


class CorrelationIdMiddleware:
    """ASGI middleware that assigns and exposes a per-request correlation ID."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = dict(scope["headers"])
        inbound = headers.get(REQUEST_ID_HEADER.encode())
        correlation_id = inbound.decode() if inbound else str(uuid.uuid4())
        token = _correlation_id.set(correlation_id)

        async def send_with_request_id(message: Message) -> None:
            if message["type"] == "http.response.start":
                response_headers = MutableHeaders(scope=message)
                response_headers.append(REQUEST_ID_HEADER, correlation_id)
            await send(message)

        try:
            await self.app(scope, receive, send_with_request_id)
        finally:
            # Reset so the value never leaks to an unrelated task reusing the context.
            _correlation_id.reset(token)
