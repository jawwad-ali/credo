# Payments Platform (MVP)

A production-grade payments API with a double-entry ledger, Stripe (test mode),
Kafka event processing, and daily reconciliation. Learning + portfolio project —
**no real money, Stripe TEST mode only**. Full spec: [`payment-platform-plan.md`](./payment-platform-plan.md).

Built phase by phase. **This is Phase 0 — the skeleton.** No payment logic yet.

## Stack

Python 3.12 · FastAPI · SQLAlchemy 2.0 (async) · PostgreSQL · Redis · Alembic ·
Docker / Compose · GitHub Actions · (Kafka, Stripe, k6, AWS arrive in later phases.)

## What Phase 0 delivers

- FastAPI app (factory + lifespan) with clear module boundaries.
- Structured JSON logging with a per-request **correlation ID** (`X-Request-ID`).
- Async **Postgres** engine and **Redis** client, wired and cleaned up on shutdown.
- `GET /healthz` (liveness) and `GET /readyz` (readiness: checks DB + Redis).
- Alembic configured (async) — ready for the Phase 1 schema.
- Tests, `ruff` (lint+format), `mypy --strict`, and **GitHub Actions CI**.
- Multi-stage `Dockerfile` (non-root) and `docker-compose` (app + Postgres + Redis).

## Project layout

```
app/
  main.py            # app factory + lifespan
  core/              # config, JSON logging, correlation-id middleware
  db/                # async engine, session, Base
  cache/             # async Redis client
  health/            # /healthz + /readyz (router → service → schemas)
  api/v1/            # versioned API router (business routes attach here later)
alembic/             # migration environment (async)
tests/               # pytest (async)
```

## Run it

### With Docker (full stack)

```bash
docker compose up --build
# API:    http://localhost:8000
# Docs:   http://localhost:8000/docs
# Health: http://localhost:8000/healthz   ->  {"status":"ok"}
# Ready:  http://localhost:8000/readyz    ->  200 when Postgres + Redis are up
```

### Locally (app only; needs Postgres + Redis reachable for /readyz)

```bash
python -m venv .venv
.venv\Scripts\activate         # Windows (PowerShell)
# source .venv/bin/activate    # macOS/Linux
pip install -r requirements-dev.txt
cp .env.example .env           # adjust if needed
uvicorn app.main:app --reload
```

## Checks (what CI runs)

```bash
ruff check .          # lint
ruff format --check . # formatting
mypy app tests        # strict type checking
pytest                # tests
```

**Phase 0 is done when:** CI is green and `/healthz` returns `{"status":"ok"}`.
