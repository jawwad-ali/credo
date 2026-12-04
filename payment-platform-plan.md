# Payment Platform (MVP) — Build Spec and Strategy

Owner: Ali Jawwad (Karachi). Built with Claude Code CLI, reviewed and cross-questioned by Ali after every phase.
This file is the single source of truth. Keep it in the repo root (you may rename it CLAUDE.md so Claude Code auto-loads it).

## 0. How Claude Code should use this doc

- Build phase by phase (section 13). Do not jump ahead. At the end of each phase, stop and summarize what was built and why, so Ali can cross-question before the next phase.
- Follow the data model (section 8), API spec (section 9), and event schema (section 10) exactly. If something here is ambiguous or looks wrong, ask before coding, do not guess.
- Respect the non-goals (section 5). Do not add scope that is not asked for.
- Follow the coding conventions (section 15) and write tests with every phase (section 14). A phase is not done until its acceptance criteria (section 13) pass.
- This is a learning project: prefer clear, well-commented code over clever code. Ali must be able to explain every major piece.

## 1. Why this project exists (the two gaps)

Two gaps keep appearing in the remote/YC jobs Ali targets:
1. No intense production-grade DevOps / cloud project (AWS, CI/CD, Docker, scaling, load testing).
2. No fintech / payments project (payments, ledger, reconciliation).

This one project fills BOTH. It is a portfolio + learning project, not a real-money business.

Honesty rule: Ali only puts on his resume what he can defend in an interview. Claude Code writes the code fast, but Ali must be able to explain every major piece (idempotency, ledger, Kafka, reconciliation, deploy) in about 2 minutes. If he cannot explain it, it is a liability, not an asset.

## 2. What it is

A payments API with a double-entry ledger, a real card flow through Stripe test mode, async event processing over Kafka, and a daily reconciliation job. A small Next.js dashboard shows payments and ledger balances.

No real money. Stripe TEST mode only. No real card numbers, no real credentials, no live keys ever.

## 3. The scale claim, told honestly

"1 million transactions per day" = about 12 transactions/second average. With peaks, design for roughly 200 to 500 tx/sec.

This is not web-scale; the skill is building it so it CAN scale. The number is only claimable if it is load-tested and proven.
- Prove throughput with a k6 load test run locally (Ali's machine has more power than AWS free tier).
- On AWS free tier, prove the system deploys and runs end to end; do not claim sustained 1M/day on a 1 GB box.
- Interview line: "Designed and load-tested for 1M/day; I ran the heavy load test locally because the free-tier box was 1 GB, and I can explain the scaling path to production."

## 4. Final tech stack

- Backend: Python 3.12 + FastAPI (Ali's strongest backend; async; Pydantic v2 validation ideal for payment inputs).
- DB access: SQLAlchemy 2.0 (async) + asyncpg; migrations with Alembic.
- Database: PostgreSQL (ledger, payments, idempotency, outbox, webhook events, reconciliation).
- Cache / rate limit / idempotency fast-path: Redis (redis-py).
- Event backbone: Kafka (single broker, self-hosted in Docker); client aiokafka or confluent-kafka-python.
- Payment provider: Stripe, test mode (official stripe SDK).
- Background work: worker processes consuming Kafka topics.
- Frontend: Next.js + React + TypeScript dashboard, built with a deliberate visual direction (see section 20), not a generic AI template.
- Containers: Docker + docker-compose for local.
- CI/CD: GitHub Actions.
- Load testing: k6.
- Cloud: AWS free tier (section 11).
- Observability: structured JSON logs with a request/correlation id; basic metrics.

## 5. Non-goals (do NOT build these in the MVP)

- No real money, no production Stripe keys.
- No KYC/AML, no onboarding flows.
- No payouts/transfers to bank accounts.
- No multi-currency FX conversion (one currency per payment is fine; store the currency code, do not convert).
- No full admin suite; the dashboard stays focused (payments list, payment detail, balances, a create-test-payment form), but it must be visually polished and intentional (section 20), not minimal-ugly.
- No ALB/MSK/ElastiCache/Fargate in the MVP (see section 11 for why and the production mapping).

## 6. Money representation (critical)

- Store money as an integer in the smallest unit (e.g. cents), never a float. Field name like `amount_minor` (BIGINT) plus `currency` (CHAR(3), ISO 4217).
- All arithmetic on integers. Only format to decimal at the UI edge.
- A payment and its ledger entries always share the same currency.

## 7. Architecture (modular monolith + workers + Kafka + one real microservice)

Decision: start with a modular monolith, not full microservices.
- Monolith = one FastAPI codebase split into modules: payments, ledger, reconciliation, webhooks, auth. One deploy.
- Why not microservices: at ~12 tx/sec and a solo dev, microservices add big ops overhead for little benefit. Splitting without a real reason is an interview red flag.
- Async still happens: an API process, a worker process (Kafka consumers), and a reconciliation job, communicating over Kafka.
- One deliberate microservice: a Notification/Receipt service, split out on purpose (independent scaling, isolation). This lets Ali honestly claim microservices experience and explain why only this one was split.

Event backbone (Kafka) in plain terms: when a payment completes, the payments module rings one bell ("PaymentSucceeded") on Kafka. Listeners react independently: the ledger writes entries, the notification service sends a receipt, reconciliation records it. Payment code does not know who listens; add a listener without touching payment code; if one listener fails, others keep working and the failed one retries.

## 8. Data model (PostgreSQL)

Use Alembic migrations. Suggested tables (Claude Code may refine names but keep the invariants):

- accounts: id (uuid pk), name, type (enum: customer, merchant, fees, cash, suspense), currency, created_at. System accounts (cash, fees, suspense) are seeded.
- payments: id (uuid pk), external_ref (nullable), amount_minor (bigint), currency, status (enum, section 12), stripe_payment_intent_id (nullable, unique), customer_account_id (fk), created_at, updated_at.
- ledger_entries: id (uuid pk), transaction_id (uuid, groups entries), account_id (fk), direction (enum: debit, credit), amount_minor (bigint), currency, payment_id (fk nullable), created_at. IMMUTABLE: never update or delete; corrections are new reversing entries.
- account_balances: account_id (pk fk), balance_minor (bigint), currency, updated_at. Updated in the SAME DB transaction as the entries, under a row lock (SELECT ... FOR UPDATE). Balance is also re-derivable by summing entries (use that in tests to assert correctness).
- idempotency_keys: key (text pk), request_fingerprint (hash of method+path+body), response_body (jsonb), response_status (int), created_at, expires_at. See section 9.
- outbox: id (uuid pk), aggregate_id (uuid), topic (text), event_type (text), payload (jsonb), created_at, published_at (nullable). See section 10.
- webhook_events: id (text pk = Stripe event id), type, payload (jsonb), received_at, processed_at (nullable). Unique id gives dedupe.
- reconciliation_breaks: id (uuid pk), run_date, payment_id (nullable), kind (enum: missing_in_ledger, missing_in_provider, amount_mismatch, status_mismatch), details (jsonb), created_at.

Ledger invariant (must hold always): for every transaction_id, sum(debits) == sum(credits), same currency. Add a test that asserts this across all transactions.

## 9. API spec

Base: `/api/v1`. Auth: `Authorization: Bearer <api_key>` (api keys stored hashed; seed one for local dev). JSON in/out. Return proper status codes (200, 201, 400, 401, 404, 409, 422, 429, 500).

Idempotency: all POST write endpoints require an `Idempotency-Key` header.
- First time: process, store (key -> response_status, response_body, request_fingerprint, expires_at ~24h), return the response.
- Replay with the same key AND same fingerprint: return the stored response, do not reprocess.
- Same key but DIFFERENT fingerprint: return 409 Conflict.

Endpoints:
- POST /payments — create a payment (amount_minor, currency, customer ref, payment method token from Stripe test). Creates a Stripe PaymentIntent (test mode). Returns payment id + status + client secret if needed.
- POST /payments/{id}/capture — capture an authorized payment.
- POST /payments/{id}/refund — full or partial refund (amount_minor optional; default full).
- GET /payments/{id} — status + amounts.
- GET /payments — list with cursor pagination.
- GET /accounts/{id}/balance — current balance (from account_balances).
- POST /webhooks/stripe — Stripe webhook receiver (verify signature; dedupe by event id; store in webhook_events; enqueue to outbox; return 200 fast). NOT behind the API-key auth; secured by Stripe signature instead.
- GET /healthz — liveness; GET /readyz — checks DB/Redis/Kafka.

## 10. Events (Kafka) and the outbox

- Topic: `payments.events`. Message key = payment_id (guarantees per-payment ordering within a partition).
- Event types (in payload `event_type`): PaymentCreated, PaymentAuthorized, PaymentCaptured, PaymentSucceeded, PaymentFailed, PaymentRefunded.
- Event payload: { event_id (uuid), event_type, payment_id, amount_minor, currency, status, occurred_at, version }.
- Outbox pattern: in the same DB transaction that changes payment state, insert a row into `outbox`. A relay (poller or Debezium-style; a simple poller is fine for MVP) reads unpublished rows, publishes to Kafka, sets published_at. This guarantees an event is never lost if the app crashes between the DB commit and the publish.
- Consumers (separate consumer groups): ledger-worker (writes ledger_entries + updates balances, idempotent by event_id), notification-service (sends receipt; the deliberate microservice), reconciliation-feed (records for the daily job). Every consumer must be idempotent: ignore an event_id it has already processed.

## 11. AWS services and the free-tier strategy

AWS free tier does not cover everything. MSK (managed Kafka), Fargate, ElastiCache, and the ALB load balancer cost money. Strategy: run most containers on one free EC2 box with Docker, and use free managed services where they exist.

Used:
- EC2 (t3.micro, 750 hrs/month, free 12 months): runs the Docker containers (FastAPI app, Kafka, Redis, workers, Nginx). "The server."
- RDS PostgreSQL (db.t3.micro, 20 GB, free 12 months): managed Postgres for ledger/payments. Offloaded from EC2 to save RAM and to learn RDS. (To stay free beyond 12 months: Postgres in a container instead.)
- Redis: ElastiCache is paid, so Redis as a Docker container on EC2. Idempotency fast-path + rate limiting.
- Kafka: MSK is paid, so Kafka self-hosted (single broker) in Docker on EC2. Event backbone.
- S3 (5 GB free): reports, exports, reconciliation files.
- Lambda (1M req/month, always free) + EventBridge (scheduler): the daily reconciliation. EventBridge decides WHEN (alarm clock); Lambda does WHAT (wakes, runs reconciliation, writes report to S3, sleeps).
- CloudWatch (limited free): logs and metrics.
- ECR (500 MB free): Docker images for CI/CD.
- IAM (free): access control.

Not used on free tier (know the production equivalent for interviews):
- ALB -> Nginx container in MVP; ALB in production.
- MSK -> self-hosted Kafka in MVP; MSK in production.
- ElastiCache -> Redis container in MVP; ElastiCache in production.
- Fargate -> containers on EC2 in MVP; Fargate/ECS in production.

Free-tier RAM caveat: free EC2 is ~1 GB RAM; Kafka alone wants ~1 GB. So Postgres goes to RDS, and the heavy load test runs locally, not on the micro box. This constraint is itself an interview point.

## 12. Payment state machine

States: created -> authorized -> captured -> succeeded; plus failed; plus refunded and partially_refunded (terminal-ish) from succeeded.
- created: payment row made, Stripe PaymentIntent created.
- authorized: funds authorized (if using auth+capture flow).
- captured: capture requested.
- succeeded: Stripe confirms success (via webhook); ledger entries written.
- failed: Stripe reports failure; no money moves; record the reason.
- refunded / partially_refunded: refund processed; reversing ledger entries written.
Map these to Stripe PaymentIntent/Charge statuses; the webhook is the source of truth for success/failure, not the API response.

## 13. Phased build plan with acceptance criteria

Phase 0 — Skeleton (local): repo, FastAPI app, docker-compose (app, Postgres, Redis), Alembic set up, /healthz, GitHub Actions running lint + tests on push. Done when: CI green on an empty-but-wired app, /healthz returns ok.

Phase 1 — Core payments + ledger (local, no Stripe, no Kafka): payments table + state machine, double-entry ledger, account_balances with row-locked updates, idempotency on POST. Done when: creating a payment writes balanced ledger entries; the ledger invariant test passes; replaying an idempotency key returns the same response without double-writing; a different fingerprint on the same key returns 409.

Phase 2 — Stripe test mode: create PaymentIntent on POST /payments; webhook receiver verifies signature, dedupes by event id, updates payment status; success writes ledger entries. Done when: a test card payment flows created -> succeeded via webhook; duplicate webhook delivery is ignored; signature failure is rejected.

Phase 3 — Kafka + outbox: state changes write to outbox in the same tx; a relay publishes to `payments.events`; a ledger consumer (idempotent) takes over writing entries from events. Done when: killing the app between DB commit and publish still results in the event being published later (outbox proven); replaying an event does not double-post to the ledger.

Phase 4 — Notification microservice: separate service consuming `payments.events`, sends a (fake/email-test) receipt on PaymentSucceeded, idempotent by event_id. Done when: it runs as its own container/deploy and processes events independently of the API.

Phase 5 — Reconciliation: job compares ledger vs Stripe for a date, writes reconciliation_breaks; local cron first, then Lambda + EventBridge on AWS, report to S3. Done when: an injected mismatch (e.g. a manually altered amount) is detected and recorded as the correct break kind.

Phase 6 — Scale and prove: indexes on hot columns, partition payments/ledger_entries by time, a read replica path for reports, Redis rate limiting. k6 load test locally. Done when: k6 report shows sustained target RPS with p95 latency and error rate recorded in the repo.

Phase 7 — Deploy to AWS free tier: EC2 + docker-compose, RDS, S3, ECR, CloudWatch, Nginx, Lambda + EventBridge; CI/CD deploys on merge to main. Done when: the public EC2 URL serves the API and a test payment works end to end on AWS.

Phase 8 — Frontend dashboard (polished, not generic): build the Next.js dashboard following the design direction and skills in section 20. Commit to a visual direction (typography, color, layout, density, motion) BEFORE writing components. Done when: the dashboard shows payments list, payment detail, account balance, and a working create-test-payment form, and it passes the design/accessibility checks in section 20 (no cliché AI-template look).

Phase 9 — Case study page: a page like the Verity case study (architecture diagram, k6 results, short demo) for the portfolio.

After each phase: Ali cross-questions Claude Code on what and why, then asks Claude (assistant) for a short mock-interview check before moving on.

## 14. Testing strategy

- Unit tests: idempotency logic, ledger entry builder, state transitions, money math.
- Integration tests with testcontainers (Postgres, Redis, Kafka): end-to-end create payment, webhook processing, outbox publish, consumer idempotency, reconciliation break detection.
- Invariant test: sum(debits) == sum(credits) per transaction, across the whole ledger.
- Idempotency tests: same key+fingerprint replay returns stored response; same key+different fingerprint returns 409; concurrent double-submit does not double-charge.
- Webhook tests: valid signature accepted, invalid rejected, duplicate event ignored.
- Target: the correctness tests (idempotency, ledger balance, dedupe) are the ones that matter most in interviews.

## 15. Coding conventions

- Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2.0 async, Alembic.
- Format + lint: ruff (and black-compatible formatting). Type hints everywhere; mypy-friendly.
- Config via environment variables only; never hardcode secrets. Provide a .env.example.
- Structured JSON logging with a correlation/request id propagated through events.
- Clear module boundaries (payments, ledger, reconciliation, webhooks, auth); no cross-module reaching into another module's internals.
- Comments explain WHY (especially idempotency, locking, outbox), not just what.

## 16. Config / environment variables (.env.example)

- DATABASE_URL, REDIS_URL, KAFKA_BOOTSTRAP_SERVERS
- STRIPE_SECRET_KEY (test), STRIPE_WEBHOOK_SECRET (test)
- API_KEY_HASH (seed key for local), APP_ENV, LOG_LEVEL
- AWS_REGION, S3_BUCKET (for reconciliation reports; local can use a mock/minio)

## 17. Security

- API auth via hashed API keys (bearer); rate limit per key in Redis.
- Stripe handles card data; this app never stores card numbers (keeps PCI scope out). Store only Stripe ids.
- Verify Stripe webhook signatures; reject unsigned/invalid.
- Never log secrets, card data, or full PII. Redact.
- Secrets from env/secret manager, never committed.

## 18. What goes on the resume (only after it is true)

- Payments: "Built a payments platform with a double-entry ledger, idempotency, Stripe test-mode integration, and a daily reconciliation job that flags ledger-vs-provider breaks."
- Distributed/events: "Event-driven with Kafka and the outbox pattern; idempotent consumers; exactly-once effects over at-least-once delivery."
- Scale: "Designed and load-tested for ~1M transactions/day (k6); partitioned tables, read replica, Redis rate limiting." Only with real k6 numbers.
- DevOps/cloud: "Dockerized; GitHub Actions CI/CD; deployed on AWS (EC2, RDS, S3, Lambda + EventBridge, ECR, CloudWatch)."
- Microservices: "Modular monolith with one service (notifications) split out deliberately for independent scaling." Explain the judgment, not just the keyword.

Do not claim: a scale number without a load test; managed services not actually used (say "self-hosted Kafka; would use MSK in production"); anything Ali cannot explain.

## 19. Open decision

- Domain + HTTPS on AWS is a small paid cost (Route 53 / certificate). Optional for the demo; use the EC2 public URL to stay free.

## 20. Frontend design direction and skills (no generic AI UI)

The frontend is NOT skipped and must not look like a default AI template. Before writing any component, commit to a visual direction: a type scale and font pairing, a color system (including a dark theme), spacing/density rules, and a motion policy. Write that direction down in the repo (a short DESIGN.md) and build to it.

Claude Code should use these skills/plugins when building and auditing the frontend (Ali provided them):

Aesthetic / anti-"AI slop":
- Frontend Design (anthropics/skills, `frontend-design@claude-plugins-official`): forces a clear visual direction, typography, and layout system before writing code; pushes past default AI templates and overused font stacks.
- TasteSkill / `design-taste-frontend` (`leonxlnx/taste-skill`): controls like variance, motion, and density, plus explicit bans on cliché AI patterns, to shape opinionated UIs.
- Impeccable: strip out generic AI UI defaults; audit and refactor screens to look intentional.

Design systems and extraction:
- UI/UX Pro Max (`nextlevelbuilder/ui-ux-pro-max-skill`): searchable database of UI styles, color palettes, font pairings, chart types, and UX guidelines across stacks.
- Extract Design System (`arvindrk/extract-design-system`): inspect a public URL via a headless browser to pull colors, fonts, and spacing into starter tokens when matching an existing brand.

React, Next.js and audits:
- Vercel React Best Practices & Composition Patterns (`vercel-labs/agent-skills`): React and Next.js performance, component architecture, and clean structure.
- Vercel Web Design Guidelines (`vercel-labs/agent-skills`): interface checks covering usability, accessibility, and frontend polish.

Hard rules for the dashboard:
- No generic AI defaults: avoid the overused centered-card-on-gradient look, default font stacks, and filler placeholder copy.
- Accessibility: proper contrast, focus states, keyboard navigation, semantic HTML (run the Vercel Web Design Guidelines audit).
- Performance: follow the Vercel React/Next best-practices skill (component structure, no needless client components, good loading states).
- Consistency: use design tokens from the committed direction; charts and tables follow one visual system.
- This is a chance to show Ali's frontend strength, so the result should look intentional and senior, while the backend/DevOps remains where the resume gaps are filled.
