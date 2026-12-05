"""Payments API: create (and capture) a payment, and read one back.

All routes require a valid API key (Bearer auth) via the router dependency.

POST is idempotent: the client must send an ``Idempotency-Key`` header. The
first call processes the payment and stores its response under that key; a repeat
with the same key replays the stored response instead of charging twice, and the
same key with a different body is a 409. Because the key is the table's primary
key, even a concurrent duplicate can't double-insert — the loser catches the
unique-violation and replays the winner's response.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import require_api_key
from app.db.session import get_db
from app.idempotency.service import IdempotencyService, build_fingerprint
from app.payments.models import Payment
from app.payments.schemas import CreatePaymentRequest, PaymentResponse
from app.payments.service import PaymentService

router = APIRouter(
    prefix="/payments",
    tags=["payments"],
    dependencies=[Depends(require_api_key)],
)

DbSession = Annotated[AsyncSession, Depends(get_db)]


@router.post("", status_code=status.HTTP_201_CREATED, response_model=PaymentResponse)
async def create_payment(
    payload: CreatePaymentRequest,
    request: Request,
    session: DbSession,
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

    # First time: process, store the response, and commit it all atomically.
    try:
        payment = await PaymentService(session).create_payment(
            amount_minor=payload.amount_minor,
            currency=payload.currency,
            customer_account_id=payload.customer_account_id,
            external_ref=payload.external_ref,
        )
        body = PaymentResponse.model_validate(payment).model_dump(mode="json")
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
