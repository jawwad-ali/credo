# Partitioning report (Phase 6)

## Decision

- `ledger_entries` is partitioned by month on `created_at` (migration 0008).
- `payments` is **not** partitioned, although the spec asks for both.

Postgres requires every unique key on a partitioned table to include the partition
column. For `payments` that was tried on PostgreSQL 16:

| Wanted | Result when partitioned by `created_at` |
|--------|-----------------------------------------|
| `stripe_payment_intent_id` unique | Refused. `(intent, created_at)` is accepted, but then the same intent can be stored twice. |
| `ledger_entries.payment_id` references `payments(id)` | Refused: no unique constraint on `id` alone. |

Both protect money records, so they were kept. Partitioning `payments` too would need
a second, unpartitioned table to enforce them.

## What it costs and what it buys

Same setup as the index report: 1,000,000 payments, 3,000,000 ledger entries,
PostgreSQL 16 in Docker (started with `--shm-size=512m`, or seeding runs out of
shared memory). Query times are the median of 5 runs.

| Ledger query | Plain table | Partitioned |
|--------------|------------:|------------:|
| Totals for one day's payments | 126 ms | 315 ms |
| Entries of one payment | 0.09 ms | 0.33 ms |

**These queries got slower.** They search by `payment_id`, not by date, so Postgres
has to look in every partition.

The gain is in managing old data. On 930,000 entries:

| Taking one month out | Time |
|----------------------|-----:|
| `DETACH PARTITION` (the rows stay in their own table) | 6.6 ms |
| `DELETE` | 477 ms, and leaves dead rows for vacuum |

For an append-only ledger, detaching is how an old month can be archived without
rewriting or deleting history.

Write speed was not measured.

## Operating it

- `python -m app.ledger.partitions` keeps 12 months ready; run it monthly.
- A row for a month with no partition is saved in `ledger_entries_default` and the
  job warns about it. That month cannot be created until those rows are moved.
- Migration 0008 took 111 seconds for 3,000,000 entries, and ledger writes wait
  during it. A large live ledger would need to be copied in batches.
