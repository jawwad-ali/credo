"""Idempotency service (spec section 9).

Lets a client safely retry a POST. The request is recorded under its
Idempotency-Key before any side effect happens, and its response is stored when it
finishes. A later request with the same key gets that stored response back instead
of charging or posting twice.

Decision table for a given key:

  * key unseen                 -> ``reserve`` it, then do the work, then ``complete``
  * same key, response stored  -> replay the stored response, do NOT reprocess
  * same key, response NULL    -> in progress (finish it or ask the client to wait)
  * same key, diff request     -> ``IdempotencyConflictError`` (HTTP 409)

"Same request" is decided by a fingerprint (a hash of method + path + body), not
by trusting the client. The key is the table's primary key, so two identical
requests racing in parallel can't both insert the row: the second hits a
unique-violation.

Reserving and completing are separate short transactions by design, so no database
connection is held while we wait on Stripe (see app/payments/router.py).
"""

import hashlib
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.idempotency.exceptions import IdempotencyConflictError
from app.idempotency.models import IdempotencyKey

# How long a stored key stays valid before it can be reused for a new request.
DEFAULT_TTL = timedelta(hours=24)


def build_fingerprint(method: str, path: str, body: bytes) -> str:
    """Return a SHA-256 hex digest (64 chars) that identifies "the same request".

    Two requests match only if method, path, and raw body all match. Pure
    function, so it is trivial to unit-test.
    """
    digest = hashlib.sha256()
    digest.update(method.upper().encode())
    digest.update(b"\n")
    digest.update(path.encode())
    digest.update(b"\n")
    digest.update(body)
    return digest.hexdigest()


class IdempotencyService:
    """Stores and replays responses keyed by the client's Idempotency-Key."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def lookup(self, key: str) -> IdempotencyKey | None:
        """Return the stored record for this key, or None if it was never seen."""
        return await self._session.get(IdempotencyKey, key)

    @staticmethod
    def ensure_match(record: IdempotencyKey, fingerprint: str) -> None:
        """Raise if an existing key is being reused for a *different* request."""
        if record.request_fingerprint != fingerprint:
            raise IdempotencyConflictError(record.key)

    async def reserve(
        self, key: str, fingerprint: str, *, ttl: timedelta = DEFAULT_TTL
    ) -> IdempotencyKey:
        """Record that this key is in progress (flushes; the caller commits)."""
        now = datetime.now(tz=UTC)
        record = IdempotencyKey(
            key=key,
            request_fingerprint=fingerprint,
            created_at=now,
            expires_at=now + ttl,
        )
        self._session.add(record)
        await self._session.flush()
        return record

    async def complete(self, record: IdempotencyKey, *, status: int, body: dict[str, Any]) -> None:
        """Store the final response for a reserved key (flushes; the caller commits)."""
        record.response_status = status
        record.response_body = body
        await self._session.flush()
