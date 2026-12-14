"""Alembic migration environment (async).

The DB URL is read from application settings (environment), and migrations run
against the async engine. `target_metadata = Base.metadata` lets
`alembic revision --autogenerate` diff the ORM models against the live schema.
No models exist in Phase 0, so no migration is generated yet; models are added
from Phase 1 and imported here so they register on the metadata.
"""

import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy import Connection, pool
from sqlalchemy.ext.asyncio import async_engine_from_config

# Import every model module so Base.metadata is fully populated before Alembic
# reads it for autogenerate / --sql. (Imported for side effects only.)
from app.accounts import models as _accounts_models  # noqa: F401
from app.consumers import models as _consumer_models  # noqa: F401
from app.core.config import get_settings
from app.db.base import Base
from app.idempotency import models as _idempotency_models  # noqa: F401
from app.ledger import models as _ledger_models  # noqa: F401
from app.outbox import models as _outbox_models  # noqa: F401
from app.payments import models as _payments_models  # noqa: F401
from app.reconciliation import models as _reconciliation_models  # noqa: F401
from app.webhooks import models as _webhook_models  # noqa: F401
from notification_service import models as _notification_models  # noqa: F401

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Inject the URL from the environment rather than alembic.ini. Alembic's config is
# a ConfigParser, where "%" starts an interpolation, so a URL-encoded password
# (e.g. "%23" for "#", as on RDS) must have each "%" doubled or Alembic fails.
config.set_main_option("sqlalchemy.url", get_settings().database_url.replace("%", "%%"))

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Generate SQL without a live DB connection ('offline' mode)."""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    """Run migrations against the live async database."""
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
