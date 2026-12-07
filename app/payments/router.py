"""Payments API: create a payment (opens a Stripe PaymentIntent) and read one back.

All routes require a valid API key (Bearer auth) and are rate limited per key, via
the router dependencies. A 429 is raised before the handler runs, so nothing is
stored and the client can retry with the same ``Idempotency-Key``.

POST is idempotent: the client must send an ``Idempotency-Key`` header. The first
call creates the payment + PaymentIntent and stores the response under that key; a
repeat with the same key replays the stored response (no second PaymentIntent), and
the same key with a different body is a 409. The key is also the idempotency table's
primary key, so a concurrent duplicate can't double-insert — the loser replays the
winner's response.

No money moves here: the payment starts in ``created`` and reaches ``succeeded``
only when Stripe confirms via webhook.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.rate_limit import enforce_rate_limit
from app.core.security import require_api_key
from app.db.session import get_db
from app.idempotency.service import IdempotencyService, build_fingerprint
from app.payments.models import Payment
from app.payments.schemas import CreatePaymentRequest, CreatePaymentResponse, PaymentResponse
from app.payments.service import PaymentService
from app.payments.stripe_gateway import PaymentGateway, get_payment_gateway

router = APIRouter(
    prefix="/payments",
    tags=["payments"],
    dependencies=[Depends(require_api_key), Depends(enforce_rate_limit)],
)

DbSession = Annotated[AsyncSession, Depends(get_db)]
Gateway = Annotated[PaymentGateway, Depends(get_payment_gateway)]


@router.post("", status_code=status.HTTP_201_CREATED, response_model=CreatePaymentResponse)
async def create_payment(
    payload: CreatePaymentRequest,
    request: Request,
    session: DbSession,
    gateway: Gateway,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> JSONResponse:
    if not idempotency_key:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Missing required Idempotency-Key header")

    idem = IdempotencyService(session)
    body_bytes = payload.model_dump_json().encode()
    fingerprint = build_fingerprint(request.method, request.url.path, body_bytes)

    # Replay path: this key was used before.
    existing = await idem.lookup(idempotency_key)
    if existing is not None:
        idem.ensure_match(existing, fingerprint)  # same key + different body -> 409
        return JSONResponse(status_code=existing.response_status, content=existing.response_body)

    # First time: create the payment + PaymentIntent, store the response, commit atomically.
    try:
        payment, client_secret = await PaymentService(session, gateway).create_payment(
            amount_minor=payload.amount_minor,
            currency=payload.currency,
            customer_account_id=payload.customer_account_id,
            external_ref=payload.external_ref,
            idempotency_key=idempotency_key,
        )
        base = PaymentResponse.model_validate(payment)
        body = CreatePaymentResponse(**base.model_dump(), client_secret=client_secret).model_dump(
            mode="json"
        )
        await idem.save(idempotency_key, fingerprint, status=status.HTTP_201_CREATED, body=body)
        await session.commit()
        return JSONResponse(status_code=status.HTTP_201_CREATED, content=body)
    except IntegrityError:
        # A concurrent request with the same key won the race and already stored
        # its response. Roll ours back and replay theirs.
        await session.rollback()
        winner = await idem.lookup(idempotency_key)
        if winner is None:
            raise  # not a duplicate-key race (e.g. a bad FK) -> let it surface
        idem.ensure_match(winner, fingerprint)
        return JSONResponse(status_code=winner.response_status, content=winner.response_body)


@router.get("/{payment_id}", response_model=PaymentResponse)
async def get_payment(payment_id: uuid.UUID, session: DbSession) -> PaymentResponse:
    payment = await session.get(Payment, payment_id)
    if payment is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Payment {payment_id} not found")
    return PaymentResponse.model_validate(payment)
