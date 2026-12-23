"""Aggregate router for /api/v1.

Business routers attach here:
    payments, accounts/balances (Phase 1); webhooks (Phase 2).
"""

from fastapi import APIRouter

from app.accounts.router import router as accounts_router
from app.payments.refund_router import router as refunds_router
from app.payments.router import router as payments_router
from app.webhooks.router import router as webhooks_router

api_v1_router = APIRouter()
api_v1_router.include_router(payments_router)
api_v1_router.include_router(refunds_router)
api_v1_router.include_router(accounts_router)
api_v1_router.include_router(webhooks_router)
