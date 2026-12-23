"""POST /payments/{id}/refund: give a customer some or all of their money back.

Authenticated, rate limited and idempotent like creating a payment, and in the same
three steps, so no database connection is held while Stripe is called:
  1. reserve the key and the money (a pending refund), then commit;
  2. ask Stripe;
  3. store Stripe's id and the response under the key.

The refund is answered as ``pending``. A webhook confirms it, and only then does the
payment's status change and the ledger get its entries.
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.rate_limit import enforce_rate_limit
from app.core.security import require_api_key
from app.db.session import get_db
from app.idempotency.replay import RESUME_AFTER, STILL_PROCESSING, replay
from app.idempotency.service import IdempotencyService, build_fingerprint
from app.payments.models import Payment, Refund
from app.payments.refunds import RefundService, refund_id_for
from app.payments.schemas import RefundRequest, RefundResponse
from app.payments.stripe_gateway import (
    PaymentGateway,
    ProviderRejectedError,
    get_payment_gateway,
)

router = APIRouter(
    prefix="/payments",
    tags=["refunds"],
    dependencies=[Depends(require_api_key), Depends(enforce_rate_limit)],
)

DbSession = Annotated[AsyncSession, Depends(get_db)]
Gateway = Annotated[PaymentGateway, Depends(get_payment_gateway)]

# Stripe may forget an idempotency key after 24 hours. Sending the same request
# after that could make a second refund.
_SAFE_TO_SEND_AGAIN = timedelta(hours=23)


@router.post(
    "/{payment_id}/refund", status_code=status.HTTP_201_CREATED, response_model=RefundResponse
)
async def refund_payment(
    payment_id: uuid.UUID,
    request: Request,
    session: DbSession,
    gateway: Gateway,
    payload: RefundRequest | None = None,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> JSONResponse:
    if not idempotency_key:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Missing required Idempotency-Key header")

    wanted = payload or RefundRequest()
    idem = IdempotencyService(session)
    refunds = RefundService(session)
    fingerprint = build_fingerprint(
        request.method, request.url.path, wanted.model_dump_json().encode()
    )
    refund_id = refund_id_for(idempotency_key)

    record = await idem.lookup(idempotency_key)
    if record is not None:
        idem.ensure_match(record, fingerprint)
        if record.response_status is not None:
            return replay(record)
        age = datetime.now(tz=UTC) - record.created_at
        if age < RESUME_AFTER:
            raise HTTPException(status.HTTP_409_CONFLICT, STILL_PROCESSING)
        # Stale: an earlier attempt got no answer from Stripe.
        refund = await session.get(Refund, refund_id)
        payment = await session.get(Payment, payment_id)
        if refund is None or payment is None:  # a reserved key always has its rows
            raise RuntimeError(f"reserved key {idempotency_key} has no refund {refund_id}")
        if refund.stripe_refund_id is None and age >= _SAFE_TO_SEND_AGAIN:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "Too old to send to Stripe again safely; check this payment in Stripe",
            )
        await session.commit()
    else:
        try:
            record = await idem.reserve(idempotency_key, fingerprint)
            payment, refund = await refunds.reserve(
                refund_id=refund_id, payment_id=payment_id, amount_minor=wanted.amount_minor
            )
            await session.commit()
        except IntegrityError:
            # A concurrent request with the same key got there first.
            await session.rollback()
            winner = await idem.lookup(idempotency_key)
            if winner is None:
                raise
            idem.ensure_match(winner, fingerprint)
            if winner.response_status is not None:
                return replay(winner)
            raise HTTPException(status.HTTP_409_CONFLICT, STILL_PROCESSING) from None

    # A webhook that already named the Stripe refund means there is nothing to ask.
    if refund.stripe_refund_id is None:
        try:
            result = await gateway.create_refund(
                intent_id=payment.stripe_payment_intent_id or "",
                amount_minor=refund.amount_minor,
                # Our own id, so this can never collide with the key of a PaymentIntent.
                idempotency_key=f"refund-{refund.id}",
                metadata={"payment_id": str(payment.id), "refund_id": str(refund.id)},
            )
        except ProviderRejectedError as exc:
            body = {"detail": f"Stripe rejected the refund: {exc}"}
            await refunds.reject(refund, str(exc))
            await idem.complete(record, status=status.HTTP_422_UNPROCESSABLE_ENTITY, body=body)
            await session.commit()
            return JSONResponse(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, content=body)

        refund.stripe_refund_id = result.id
        await session.flush()
        # A webhook may have confirmed the refund while we were waiting for Stripe.
        await session.refresh(refund)

    content = RefundResponse.model_validate(refund).model_dump(mode="json")
    await idem.complete(record, status=status.HTTP_201_CREATED, body=content)
    await session.commit()
    return JSONResponse(status_code=status.HTTP_201_CREATED, content=content)
