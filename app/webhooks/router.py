"""Stripe webhook receiver.

NOT behind API-key auth — it is secured by the Stripe signature instead (verified
in the gateway; a bad signature becomes a 400 via the registered handler). It
returns 200 quickly so Stripe stops retrying, and all state changes commit in one
transaction.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.payments.stripe_gateway import PaymentGateway, get_payment_gateway
from app.webhooks.service import WebhookService

router = APIRouter(prefix="/webhooks", tags=["webhooks"])

DbSession = Annotated[AsyncSession, Depends(get_db)]
Gateway = Annotated[PaymentGateway, Depends(get_payment_gateway)]


@router.post("/stripe")
async def stripe_webhook(request: Request, session: DbSession, gateway: Gateway) -> JSONResponse:
    payload = await request.body()
    signature = request.headers.get("Stripe-Signature", "")
    # Verify first: raises WebhookVerificationError -> 400 before any processing.
    event = gateway.construct_event(payload, signature)

    result = await WebhookService(session).process(event)
    await session.commit()
    return JSONResponse(
        status_code=status.HTTP_200_OK, content={"received": True, "result": result}
    )
