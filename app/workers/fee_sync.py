"""Fee worker: books Stripe's processing fee once Stripe has worked it out.

Runs as its own process (``python -m app.workers.fee_sync``). It is separate from
the ledger worker so that a slow or unreachable Stripe delays only the fees, never
the posting of captures.
"""

import asyncio
import logging

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

# Not used by name: payments and ledger_entries have foreign keys to accounts, so
# this process must load the Account model.
from app.accounts import models as _accounts_models  # noqa: F401
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.payments.fee_sync import FeeSync
from app.payments.stripe_gateway import StripeGateway

logger = logging.getLogger(__name__)

_POLL_INTERVAL_SECONDS = 10.0


async def run_fee_sync(settings: Settings) -> None:
    """Run the fee loop forever (the process entrypoint).

    Not unit-tested directly — the testable logic is FeeSync.run_once.
    """
    engine = create_async_engine(settings.database_url)
    fee_sync = FeeSync(async_sessionmaker(engine, expire_on_commit=False), StripeGateway(settings))
    try:
        while True:
            recorded = await fee_sync.run_once()
            if recorded:
                logger.info("stripe_fees_recorded", extra={"count": recorded})
            await asyncio.sleep(_POLL_INTERVAL_SECONDS)
    finally:
        await engine.dispose()


def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    asyncio.run(run_fee_sync(settings))


if __name__ == "__main__":
    main()
