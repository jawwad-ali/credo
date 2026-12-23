# Credo

**Payments API with a double-entry ledger**: Stripe (test mode), Kafka events, refunds and a daily check of the books against Stripe. FastAPI and PostgreSQL behind a Next.js dashboard, deployed on AWS with Terraform.

![CI](https://img.shields.io/github/actions/workflow/status/jawwad-ali/credo/ci.yml?style=flat-square&label=CI)
![License: MIT](https://img.shields.io/badge/License-MIT-blue?style=flat-square)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?style=flat-square&logo=postgresql&logoColor=white)
![Kafka](https://img.shields.io/badge/Kafka-231F20?style=flat-square&logo=apachekafka&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-000?style=flat-square&logo=nextdotjs&logoColor=white)
![Terraform](https://img.shields.io/badge/Terraform-844FBA?style=flat-square&logo=terraform&logoColor=white)

**[Read the case study](https://www.alijawwad.com/projects/credo)** · [AWS deployment](./docs/deploy.md) · [Load test](./perf/load-report.md) · [Dashboard](./frontend/README.md)

> **Learning and portfolio project. No real money: Stripe test mode only.** There is no live
> demo, because the AWS servers run only during work sessions.

## About

A customer double-clicks. A reply gets lost and the app asks again. Stripe sends the same notice
twice. A server stops halfway. Credo treats all of these as normal: each payment is charged once,
every cent is written down on both sides of a ledger, and once a day the ledger is compared with
what Stripe says.

*Credo* is Latin for "I trust", the root of the word *credit*.

![A test payment in the dashboard: where the $78.89 went, and the ledger entries whose debits and credits match](./docs/screenshots/15-live-ledger.png)

## How a payment travels

```mermaid
flowchart TB
  Client -->|request with an Idempotency-Key| API[FastAPI]
  API <-->|create payment, signed webhook| Stripe
  API -->|status and event, saved together| DB[(PostgreSQL)]
  DB --> Relay[outbox relay] --> Kafka
  Kafka --> Ledger[ledger worker] -->|ledger entries| DB
  Kafka --> Notify[notification service]
  Stripe -->|its fee, a little later| Fee[fee-sync worker] --> DB
  Stripe --> Daily[daily reconciliation]
  DB --> Daily
```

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

## What it does

- **Double-entry ledger.** Debits always equal credits, checked on every write and in tests.
  Money is whole cents, never decimals. Corrections add new entries; the code never edits old
  ones (the database itself would still allow it).
- **Idempotency.** Every write needs an `Idempotency-Key`. A repeat gets the stored answer, and
  the same key with a different body gets `409`.
- **Outbox over Kafka.** A payment's new status and its event are saved in one transaction, so an
  event cannot be lost. Consumers may see an event twice and still act once.
- **Reconciliation.** A daily job compares the ledger with Stripe and stores every difference. On
  AWS it runs on EventBridge and Lambda, files reports in S3, and emails if it fails or never runs.
- **Deploys.** A push to `main` runs the tests, builds the images and updates the servers. A
  release that crashes is put back to the previous one. GitHub holds no AWS keys (OIDC). AWS scans
  every image for known holes, but the result is read by hand and does not block a deploy.
- **Network.** Only CloudFront faces the internet. The servers and the database have no public
  address, and there is no SSH port.

## Tech stack

| Layer | Choice |
|------|--------|
| API | Python 3.12 · FastAPI · Pydantic v2 |
| Data | PostgreSQL 16 · SQLAlchemy 2.0 (async) · Alembic |
| Rate limit | Redis |
| Events | Kafka with a transactional outbox |
| Payments | Stripe, test mode |
| Dashboard | Next.js · React · TypeScript |
| Infra | Terraform · AWS (CloudFront, EC2, RDS, Lambda, EventBridge, S3) · Docker · GitHub Actions |
| Load test | k6 |

## Project layout

```
app/                    the API and its background jobs
  payments/  ledger/  accounts/  webhooks/  reconciliation/
  outbox/ messaging/ events/ consumers/     from database to Kafka and back
  workers/              relay, ledger worker, fee sync
notification_service/   the one separate service: receipts from Kafka events
frontend/               operator dashboard (Next.js)
infra/                  Terraform for AWS
perf/                   load test, index and partition reports
docs/                   AWS deployment, with screenshots
tests/                  pytest; integration tests start their own Postgres, Kafka and Redis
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

The design peak of 200–500/s was **not reached**. One reason, a database connection held while
waiting for Stripe, has since been fixed but not measured again. The rest is in
[`perf/load-report.md`](./perf/load-report.md).

```bash
WORKERS=4 DURATION=5m perf/loadtest/run.sh "25"
```

## Checks (what CI runs)

```bash
ruff check .          # lint
ruff format --check . # formatting
mypy app notification_service tests perf  # strict type checking
pytest                # tests (needs Docker running)
```

## Status and limits

Everything above is built. The payment flow, automatic deploys, rollback and the daily check have
each run on AWS; [`docs/deploy.md`](./docs/deploy.md) records what was tested and what was not.

- **USD only.** The ledger does no currency exchange, so other currencies are refused.
- **Refunds** have run against Stripe test mode on the local stack, not on AWS.
- **One server per tier, in one AWS zone.** A normal deploy stops the API for about 10 seconds.
- **No capture endpoint** and no payouts to merchants.
- The automated tests fake Stripe.

## License

[MIT](./LICENSE) © [Ali Jawwad](https://www.alijawwad.com)
