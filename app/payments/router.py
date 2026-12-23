"""Payments API: create a payment (opens a Stripe PaymentIntent), list payments, read one
back and read its ledger entries.

All routes require a valid API key (Bearer auth) and are rate limited per key, via
the router dependencies. A 429 is raised before the handler runs, so nothing is
stored and the client can retry with the same ``Idempotency-Key``.

POST is idempotent: the client must send an ``Idempotency-Key`` header. The first
call creates the payment + PaymentIntent and stores the response under that key; a
repeat with the same key replays the stored response (no second PaymentIntent), and
the same key with a different body is a 409.

The POST runs in three steps, and the Stripe call is made with NO database
transaction open, so a slow Stripe call never holds a database connection:
  1. short transaction: reserve the key (response NULL = in progress) + insert the
     payment row, then commit;
  2. call Stripe (outside any transaction) with our key as Stripe's idempotency key;
  3. short transaction: attach the PaymentIntent id, store the response, commit.

If the process dies between steps, a retry with the same key finds an in-progress row
that is older than RESUME_AFTER and carries on from step 2. Stripe's idempotency key
makes that safe: it returns the PaymentIntent it already created. A retry of a row
that is still fresh gets 409, so two live requests never both call Stripe.

No money moves here: the payment starts in ``created`` and reaches ``succeeded``
only when Stripe confirms via webhook.
"""

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.rate_limit import enforce_rate_limit
from app.core.security import require_api_key
from app.db.session import get_db
from app.idempotency.replay import RESUME_AFTER, STILL_PROCESSING, replay
from app.idempotency.service import IdempotencyService, build_fingerprint
from app.ledger.schemas import LedgerEntryResponse
from app.ledger.service import LedgerService
from app.payments.models import Payment, PaymentStatus
from app.payments.queries import InvalidCursorError, decode_cursor, list_payments
from app.payments.schemas import (
    CreatePaymentRequest,
    CreatePaymentResponse,
    PaymentListResponse,
    PaymentResponse,
)
from app.payments.service import PaymentService, payment_id_for
from app.payments.stripe_gateway import (
    PaymentGateway,
    ProviderRejectedError,
    get_payment_gateway,
)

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
    payments = PaymentService(session, gateway)
    body_bytes = payload.model_dump_json().encode()
    fingerprint = build_fingerprint(request.method, request.url.path, body_bytes)
    payment_id = payment_id_for(idempotency_key)

    record = await idem.lookup(idempotency_key)
    if record is not None:
        idem.ensure_match(record, fingerprint)  # same key + different body -> 409
        if record.response_status is not None:
            return replay(record)  # finished before: replay, do not reprocess
        if datetime.now(tz=UTC) - record.created_at < RESUME_AFTER:
            # Probably still running in another request; do not call Stripe twice.
            raise HTTPException(status.HTTP_409_CONFLICT, STILL_PROCESSING)
        # Stale: an earlier attempt stopped part-way (e.g. the process died). Carry on
        # from step 2 below.
        payment = await session.get(Payment, payment_id)
        if payment is None:  # the reserved key always has its payment row
            raise RuntimeError(f"reserved key {idempotency_key} has no payment {payment_id}")
        # Ending this read-only transaction now frees its connection before Stripe.
        await session.commit()
    else:
        # Step 1: reserve the key and record the payment, then commit at once.
        try:
            record = await idem.reserve(idempotency_key, fingerprint)
            now = datetime.now(tz=UTC)
            payment = await payments.record_created(
                payment_id=payment_id,
                amount_minor=payload.amount_minor,
                currency=payload.currency,
                customer_account_id=payload.customer_account_id,
                external_ref=payload.external_ref,
                created_at=now,
            )
            await session.commit()
        except IntegrityError:
            # A concurrent request with the same key got there first.
            await session.rollback()
            winner = await idem.lookup(idempotency_key)
            if winner is None:
                raise  # not a duplicate-key race -> let it surface
            idem.ensure_match(winner, fingerprint)
            if winner.response_status is not None:
                return replay(winner)
            raise HTTPException(status.HTTP_409_CONFLICT, STILL_PROCESSING) from None

    # Step 2: Stripe, with no transaction open.
    try:
        client_secret = await payments.open_intent(payment, idempotency_key=idempotency_key)
    except ProviderRejectedError as exc:
        # A final answer, so it is stored: the same key gets the same refusal.
        refusal = {"detail": f"Stripe rejected the payment: {exc}"}
        payment.status = PaymentStatus.failed
        await idem.complete(record, status=status.HTTP_422_UNPROCESSABLE_ENTITY, body=refusal)
        await session.commit()
        return JSONResponse(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, content=refusal)

    # Step 3: store the response under the key and commit.
    base = PaymentResponse.model_validate(payment)
    body = CreatePaymentResponse(**base.model_dump(), client_secret=client_secret).model_dump(
        mode="json"
    )
    await idem.complete(record, status=status.HTTP_201_CREATED, body=body)
    await session.commit()
    return JSONResponse(status_code=status.HTTP_201_CREATED, content=body)


@router.get("", response_model=PaymentListResponse)
async def get_payments(
    session: DbSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    payment_status: Annotated[PaymentStatus | None, Query(alias="status")] = None,
    cursor: str | None = None,
) -> PaymentListResponse:
    try:
        after = decode_cursor(cursor) if cursor else None
    except InvalidCursorError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid cursor") from None
    page, next_cursor = await list_payments(
        session, limit=limit, status=payment_status, after=after
    )
    items = [PaymentResponse.model_validate(payment) for payment in page]
    return PaymentListResponse(items=items, next_cursor=next_cursor)


async def _require_payment(session: AsyncSession, payment_id: uuid.UUID) -> Payment:
    payment = await session.get(Payment, payment_id)
    if payment is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Payment {payment_id} not found")
    return payment


@router.get("/{payment_id}", response_model=PaymentResponse)
async def get_payment(payment_id: uuid.UUID, session: DbSession) -> PaymentResponse:
    return PaymentResponse.model_validate(await _require_payment(session, payment_id))


@router.get("/{payment_id}/ledger", response_model=list[LedgerEntryResponse])
async def get_payment_ledger(
    payment_id: uuid.UUID, session: DbSession
) -> list[LedgerEntryResponse]:
    """Every ledger entry of a payment; empty until its money has moved."""
    await _require_payment(session, payment_id)
    return await LedgerService(session).entries_for_payment(payment_id)
