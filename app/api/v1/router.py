"""Aggregate router for /api/v1.

Business routers attach here in later phases:
    payments  (Phase 1), webhooks (Phase 2), accounts/balances (Phase 1).
Empty for now — Phase 0 only proves the skeleton is wired.
"""

from fastapi import APIRouter

api_v1_router = APIRouter()
