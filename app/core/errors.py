"""Translate domain exceptions into consistent HTTP responses.

This keeps the services free of HTTP concerns: they raise plain domain
exceptions, and these handlers (registered on the app) map each to a status code
and a JSON body shaped like FastAPI's own errors (``{"detail": ...}``).
"""

import logging

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from app.accounts.exceptions import AccountBalanceNotFoundError
from app.idempotency.exceptions import IdempotencyConflictError
from app.ledger.exceptions import LedgerError
from app.payments.exceptions import (
    PaymentNotFoundError,
    PaymentNotRefundableError,
    RefundBeforePaymentError,
    RefundTooLargeError,
)
from app.payments.stripe_gateway import PaymentProviderError, WebhookVerificationError

logger = logging.getLogger(__name__)


def _json_error(status_code: int, detail: str) -> JSONResponse:
    return JSONResponse(status_code=status_code, content={"detail": detail})


async def _handle_idempotency_conflict(
    _request: Request, exc: IdempotencyConflictError
) -> JSONResponse:
    return _json_error(status.HTTP_409_CONFLICT, str(exc))


async def _handle_balance_not_found(
    _request: Request, exc: AccountBalanceNotFoundError
) -> JSONResponse:
    return _json_error(status.HTTP_404_NOT_FOUND, str(exc))


async def _handle_ledger_error(_request: Request, exc: LedgerError) -> JSONResponse:
    # Reaching here means an internal invariant failed: log it, hide the details.
    logger.error("ledger error", exc_info=exc)
    return _json_error(status.HTTP_500_INTERNAL_SERVER_ERROR, "Internal ledger error")


async def _handle_webhook_verification(
    _request: Request, exc: WebhookVerificationError
) -> JSONResponse:
    return _json_error(status.HTTP_400_BAD_REQUEST, "Invalid Stripe webhook signature")


async def _handle_payment_not_found(_request: Request, exc: PaymentNotFoundError) -> JSONResponse:
    return _json_error(status.HTTP_404_NOT_FOUND, str(exc))


async def _handle_refund_conflict(
    _request: Request, exc: PaymentNotRefundableError | RefundBeforePaymentError
) -> JSONResponse:
    return _json_error(status.HTTP_409_CONFLICT, str(exc))


async def _handle_refund_too_large(_request: Request, exc: RefundTooLargeError) -> JSONResponse:
    return _json_error(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc))


async def _handle_provider_error(_request: Request, exc: PaymentProviderError) -> JSONResponse:
    # Stripe's own message can describe our account, so it is logged, not returned.
    logger.warning("payment provider error", exc_info=exc)
    return _json_error(
        status.HTTP_502_BAD_GATEWAY,
        "No answer from the payment provider; retry in a minute with the same Idempotency-Key",
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Register domain-exception -> HTTP-response handlers on the app."""
    app.add_exception_handler(IdempotencyConflictError, _handle_idempotency_conflict)  # type: ignore[arg-type]
    app.add_exception_handler(AccountBalanceNotFoundError, _handle_balance_not_found)  # type: ignore[arg-type]
    app.add_exception_handler(LedgerError, _handle_ledger_error)  # type: ignore[arg-type]
    app.add_exception_handler(WebhookVerificationError, _handle_webhook_verification)  # type: ignore[arg-type]
    app.add_exception_handler(PaymentNotFoundError, _handle_payment_not_found)  # type: ignore[arg-type]
    app.add_exception_handler(PaymentNotRefundableError, _handle_refund_conflict)  # type: ignore[arg-type]
    app.add_exception_handler(RefundBeforePaymentError, _handle_refund_conflict)  # type: ignore[arg-type]
    app.add_exception_handler(RefundTooLargeError, _handle_refund_too_large)  # type: ignore[arg-type]
    app.add_exception_handler(PaymentProviderError, _handle_provider_error)  # type: ignore[arg-type]
