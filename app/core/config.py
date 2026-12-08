"""Application configuration.

All configuration comes from environment variables (or a local .env file),
never from hardcoded values. This keeps secrets out of source control and lets
the same image run in local/CI/AWS by changing only the environment.

See `.env.example` for the full list of variables.
"""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed settings loaded from the environment.

    Defaults are safe *local-development* values only (no real secrets). In CI
    and on AWS these are overridden by real environment variables. Fields for
    later phases (Stripe, Kafka, AWS) are declared now so the wiring is ready.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- Application ---
    app_env: str = "local"
    log_level: str = "INFO"

    # --- PostgreSQL (async SQLAlchemy driver) ---
    database_url: str = "postgresql+asyncpg://payments:payments@localhost:5432/payments"
    # Optional read replica for reports; empty means read from the primary.
    database_replica_url: str = ""

    # --- Redis (idempotency fast-path + rate limiting, used from Phase 1) ---
    redis_url: str = "redis://localhost:6379/0"

    # --- Rate limit: requests allowed per API key in each window ---
    # 15 per second per key, chosen from the target (~12 payments/s average for
    # 1M/day, with headroom). Measured in perf/load-report.md.
    rate_limit_requests: int = Field(default=15, gt=0)
    rate_limit_window_seconds: int = Field(default=1, gt=0)

    # --- Kafka (event backbone, used from Phase 3) ---
    kafka_bootstrap_servers: str = "localhost:9092"

    # --- Stripe (TEST mode only, used from Phase 2). Never commit real keys. ---
    stripe_secret_key: str = ""
    stripe_webhook_secret: str = ""

    # --- Auth (seed hashed API key, used from Phase 1) ---
    api_key_hash: str = ""

    # --- AWS (used from Phase 5/7) ---
    aws_region: str = "us-east-1"
    s3_bucket: str = ""


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance.

    Cached so the environment is parsed once per process and the same object is
    reused by dependencies, the engine factory, etc.
    """
    return Settings()
