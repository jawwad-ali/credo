"""Accounts API: read an account's balance.

All routes require a valid API key (Bearer auth) via the router dependency.
A missing account surfaces as AccountBalanceNotFoundError -> 404 through the
registered exception handler.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.accounts.schemas import BalanceResponse
from app.accounts.service import BalanceService
from app.core.security import require_api_key
from app.db.session import get_db

router = APIRouter(
    prefix="/accounts",
    tags=["accounts"],
    dependencies=[Depends(require_api_key)],
)


@router.get("/{account_id}/balance", response_model=BalanceResponse)
async def get_balance(
    account_id: uuid.UUID,
    session: Annotated[AsyncSession, Depends(get_db)],
) -> BalanceResponse:
    balance = await BalanceService(session).get_balance(account_id)
    return BalanceResponse.model_validate(balance)
