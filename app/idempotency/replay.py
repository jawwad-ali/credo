"""What the POST routes share when a key has been seen before."""

from datetime import timedelta

from fastapi.responses import JSONResponse

from app.idempotency.models import IdempotencyKey

# A key that has been in progress this long is assumed to belong to a dead attempt.
# Longer than the slowest Stripe call (stripe_gateway.py), so a live request is
# never resumed by mistake.
RESUME_AFTER = timedelta(seconds=60)
STILL_PROCESSING = "This request is still being processed; retry shortly with the same key"


def replay(record: IdempotencyKey) -> JSONResponse:
    """The response stored under a finished key."""
    return JSONResponse(status_code=record.response_status or 0, content=record.response_body)
