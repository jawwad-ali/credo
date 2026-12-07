# Index report (Phase 6)

## Setup

- PostgreSQL 16 in a local Docker container (Windows host).
- 1,000,000 payments over 100 days, 3,000,000 ledger entries, 100 unpublished
  outbox rows (`seed.sql`).
- `explain.sql` holds the application's frequent queries, written by hand to match
  what the code sends.
- Times are the median of 5 runs with a warm cache. Unchanged queries differed by up
  to about 30% between the two sets, so treat small differences as noise.

## Results

| Query | Without index | With `ix_payments_created_at` |
|-------|--------------:|------------------------------:|
| Reconciliation: old single `OR` query | 73 ms, full scan | 91 ms, **still a full scan** |
| Reconciliation: one day of payments | 45 ms, full scan | **2.8 ms**, new index |
| Reconciliation: intents outside the day | 0.1 ms | 0.1 ms |
| Reconciliation: ledger totals for the day | 151 ms, full scan | 195 ms, full scan |
| Webhook: payment by Stripe intent id | 0.07 ms | 0.09 ms |
| Relay: next unpublished events | 0.3 ms | 0.4 ms |

## What changed and why

1. **Added `ix_payments_created_at`** (21 MB on a 112 MB table). It is built
   `CONCURRENTLY`, so payments can still be written during the migration.
2. **Split the reconciliation query.** The index alone changed nothing: Postgres
   answered `date range OR intent id list` by reading the whole table. As two
   queries, each uses an index.
3. **Replaced `IN (...)` with `= ANY(array)`** where the list grows with traffic.
   `IN` sends one parameter per value and asyncpg allows 32767, so reconciliation
   crashed on any day busier than that. Covered by
   `tests/integration/test_reconciliation_large_day.py`.

Webhook and relay lookups already had suitable indexes.

## Left alone

- **Ledger totals** still scans `ledger_entries` although `payment_id` is indexed:
  that is the planner's choice for a list of 10,000 ids. The job runs once a day, so
  it is not tuned.
- **No other new indexes.** Every index slows down writes, so a column gets one only
  when a real query filters on it.

## Known limit

Reconciliation holds a whole day in memory and reads Stripe 100 intents per request.
At 1,000,000 payments a day that is about 10,000 requests, and the job would need to
work in batches. This has not been built or load-tested.
