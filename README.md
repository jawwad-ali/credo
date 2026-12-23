# Credo

**Production-grade payments API with a double-entry ledger** — Stripe (test mode), Kafka event processing, and daily reconciliation. Built with FastAPI, PostgreSQL, Redis, and Docker.

![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?style=flat-square&logo=postgresql&logoColor=white)
![Redis](https://img.shields.io/badge/Redis-DC382D?style=flat-square&logo=redis&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2496ED?style=flat-square&logo=docker&logoColor=white)
![License: MIT](https://img.shields.io/badge/License-MIT-blue?style=flat-square)
![CI](https://img.shields.io/github/actions/workflow/status/jawwad-ali/credo/ci.yml?style=flat-square&label=CI)
![Last commit](https://img.shields.io/github/last-commit/jawwad-ali/credo?style=flat-square)

> ***Credo*** is Latin for *"I trust"* — the root of the word **credit**. Every payment is an act of trust; a double-entry ledger is how you keep it honest.

> ⚠️ **Learning + portfolio project. No real money — Stripe TEST mode only.** Built phase by phase. Full spec: [`payment-platform-plan.md`](./payment-platform-plan.md). **Current status: Phase 6 (scale and load test) done locally.**

## About

Credo is a payments backend designed the way a real one has to be: correct under concurrency, reliable under failure, and provably scalable. It centers on a double-entry ledger (every peso accounted for), idempotent write APIs (no double charges), an outbox-backed Kafka event flow (no lost events), and a daily reconciliation job that flags ledger-vs-provider breaks. A polished Next.js dashboard sits on top.

## Where a $15.00 payment goes

| Account | When the payment succeeds | When Stripe's fee is known | Result |
|---|---:|---:|---:|
| Cash | +15.00 | −0.74 | **14.26**, what Stripe pays out |
| Stripe processing fees (cost) | | +0.74 | 0.74 |
| Merchant (owed to them) | −14.12 | | 14.12 |
| Platform fee (revenue) | −0.88 | | 0.88 |

Positive is a debit, negative a credit; every column sums to zero.

**The merchant pays the platform fee, 3.9% + 30¢**, out of their share. Out of that the platform
pays Stripe (2.9% + 30¢ for a standard card) and keeps the rest: $0.14 here, $1.00 on a $100
sale. The fee was first 2.9% flat, below Stripe's price; booking Stripe's fee made the loss on
every payment visible.

**This covers domestic cards only.** Stripe adds 1.5% for international cards and 1% more when
it has to convert the currency
([Stripe pricing](https://stripe.com/us/payments/pricing)). That is more than the 1% margin,
so those payments still lose money. A fee that depends on the card type is not built.

Stripe does not send its fee with the success webhook (with async capture it is worked out a
little later), so the capture is booked at once and the `fee-sync` worker comes back for the
fee. It polls rather than relying on a second webhook, so a missed one cannot lose a fee. The
`stripe_fees` table (one row per payment) makes a double booking impossible.

Limits: the fixed 30 assumes a two-decimal currency such as USD; the worker asks Stripe about
one payment at a time (a few per second), so very high volume
would need Stripe's balance-transaction list instead; it looks back 7 days; a fee in a
different currency from the payment is saved and logged but not booked (no FX here).

## Refunds

`POST /api/v1/payments/{id}/refund` with an `Idempotency-Key` header. Send
`{"amount_minor": 500}` to return part of a payment, or no body to return all that is left.

- The answer is `pending`. A Stripe webhook confirms it, and only then does the payment
  become `partially_refunded` or `refunded` and the ledger get its entries: debit the
  merchant, credit cash.
- **The fees are not returned.** Stripe keeps its fee on a refund
  ([Stripe support](https://support.stripe.com/questions/understanding-fees-for-refunded-payments))
  and the platform keeps its own, so after a full refund of $100 the merchant owes $4.20.
- The payment row is locked while the money is reserved, so two requests cannot refund the
  same money.
- A bank can turn a refund down after Stripe reported it as succeeded. The ledger then gets
  the opposite entries and the money can be refunded again.
- A refund made in the Stripe dashboard is picked up from its webhook.

Limits: a merchant's balance can go below zero and nothing collects it (there are no
payouts); an attempt Stripe never answered is not sent again after 23 hours, so its amount
stays held until a webhook arrives or someone checks Stripe; reconciliation does not yet
compare refunds with Stripe's.

## Engineering focus (what it demonstrates)

- **Double-entry ledger** — immutable entries; `sum(debits) == sum(credits)` enforced and tested; money stored as integer minor units (never floats).
- **Idempotency** — every write API keyed by `Idempotency-Key`; replays return the stored response, mismatched bodies return `409`.
- **Event-driven** — the transactional **outbox pattern** over Kafka; idempotent consumers (exactly-once *effects* over at-least-once delivery).
- **Reconciliation** — a scheduled job that compares the ledger against the provider and records every break.
- **Ops** — structured JSON logs with a per-request correlation ID, liveness/readiness probes, Docker, CI/CD, and a k6-proven scaling story.

## Tech stack

| Layer | Choice |
|------|--------|
| API | Python 3.12 · FastAPI · Pydantic v2 |
| Data | PostgreSQL · SQLAlchemy 2.0 (async) · Alembic |
| Cache / rate limit | Redis |
| Events | Kafka + outbox *(Phase 3)* |
| Payments | Stripe, test mode *(Phase 2)* |
| Frontend | Next.js · React · TypeScript *(Phase 8)* |
| Infra | Docker · docker-compose · GitHub Actions · k6 · AWS free tier |

## Project layout

```
app/
  main.py          app factory + lifespan
  core/            config, JSON logging, correlation-id middleware
  db/              async engine, session, Base
  cache/           async Redis client
  health/          /healthz + /readyz  (router -> service -> schemas)
  api/v1/          versioned API router (business routes attach here)
alembic/           async migration environment
tests/             pytest (async)
```

## Getting started

### With Docker (full stack)

```bash
docker compose up --build
# API:    http://localhost:8000
# Docs:   http://localhost:8000/docs
# Health: http://localhost:8000/healthz   ->  {"status":"ok"}
# Ready:  http://localhost:8000/readyz    ->  200 when Postgres + Redis are up
```

### Locally (app only)

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows (PowerShell)
# source .venv/bin/activate     # macOS/Linux
pip install -r requirements-dev.txt
cp .env.example .env
uvicorn app.main:app --reload
```

### Daily reconciliation

Compares one UTC day of the ledger with Stripe and stores any differences in
`reconciliation_breaks`. Needs a Stripe **test** key (`STRIPE_SECRET_KEY`) in `.env`.

```bash
docker compose run --rm reconciliation        # yesterday
docker compose run --rm reconciliation python -m app.reconciliation.job --date 2026-12-05
```

To schedule it locally, add a cron entry (02:00 on a machine set to UTC):

```cron
0 2 * * * docker compose -f /path/to/credo/docker-compose.yml run --rm -T reconciliation
```

Exit code `0` means the check ran (breaks are logged and stored); non-zero means it
could not run.

**Read replica.** The Compose stack runs `postgres-replica`, a streaming copy of the
database, and the job reads from it (`DATABASE_REPLICA_URL`). It only does so once
the replica has replayed everything the primary had when the job started; if the
replica is behind or down, the job reads from the primary, so lag never shows up as
a false break. Results are always written to the primary. No replication slot is
set up, so a replica that was down for very long may be unable to resume; remove its
volume and it clones the primary again.

### Ledger partitions

`ledger_entries` is partitioned by month. The migration creates a year of months in
advance; run this monthly to keep them coming (cron: `0 3 1 * *`):

```bash
docker compose run --rm -T ledger-partitions
```

## Load test

On one laptop, with Stripe faked as a 300 ms pause and four API processes, the whole
pipeline sustained **25 payments/s for 5 minutes** with no errors and p95 585 ms.
The 200–500/s design peak is **not** reached; the report explains where it is limited:
[`perf/load-report.md`](./perf/load-report.md).

```bash
WORKERS=4 DURATION=5m perf/loadtest/run.sh "25"
```

## Checks (what CI runs)

```bash
ruff check .          # lint
ruff format --check . # formatting
mypy app notification_service tests perf  # strict type checking
pytest                # tests
```

## Roadmap

| Phase | Scope | Status |
|------:|-------|:------:|
| 0 | Skeleton: app, logging, health, Docker, CI | ✅ |
| 1 | Core payments + double-entry ledger + idempotency | ✅ |
| 2 | Stripe test mode + webhooks | ✅ |
| 3 | Kafka + outbox + idempotent ledger consumer | ✅ |
| 4 | Notification microservice | ✅ |
| 5 | Reconciliation (local → Lambda + EventBridge) | ✅ local · AWS in Phase 7 |
| 6 | Scale & prove (indexes, partitioning, k6) | ✅ measured · peak target not reached |
| 7 | Deploy to AWS free tier | ⬜ |
| 8 | Next.js dashboard | ⬜ |
| 9 | Case-study page | ⬜ |

Payments are USD only: the ledger does no currency exchange, so other currencies are refused.

Not built yet: a capture endpoint. The tests fake
Stripe; the payment and refund flows have also been run against Stripe test mode.

## License

[MIT](./LICENSE) © Ali Jawwad
