"""API authentication: a simple Bearer API-key scheme.

The server never stores the raw key, only its SHA-256 hash (`API_KEY_HASH` in the
environment). A client sends ``Authorization: Bearer <key>``; we hash what they
sent and compare it to the stored hash in constant time.

`require_api_key` is a FastAPI dependency: add it to a router/endpoint and every
request must present a valid key or get 401. (A single shared key is enough for
this MVP; per-merchant keys would swap the lookup for a table.)
"""

import hashlib
import secrets
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import Settings, get_settings

# auto_error=False: return None when the header is missing so we can send our own
# 401 (with WWW-Authenticate) instead of HTTPBearer's default 403.
_bearer_scheme = HTTPBearer(auto_error=False)


def hash_api_key(raw_key: str) -> str:
    """Return the SHA-256 hex digest of a raw API key."""
    return hashlib.sha256(raw_key.encode()).hexdigest()


async def require_api_key(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> str:
    """Allow the request only if it carries a valid Bearer API key.

    Returns the key's hash, which identifies the caller (used for rate limiting).
    """
    expected_hash = settings.api_key_hash
    if not expected_hash:
        # Misconfiguration: refuse rather than silently allow everyone through.
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="API authentication is not configured",
        )

    provided_hash = hash_api_key(credentials.credentials) if credentials else ""
    # constant-time compare so timing can't leak how much of the key matched.
    if not credentials or not secrets.compare_digest(provided_hash, expected_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API key",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return provided_hash
