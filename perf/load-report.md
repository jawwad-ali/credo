# Load test report (Phase 6)

## Summary

| Question | Answer |
|----------|--------|
| Sustained rate that passed | **25 payments/s for 5 minutes**: 0 errors, create p95 585 ms |
| 1,000,000 a day needs | about 12/s on average, so this has about 2x headroom |
| Design peak of 200–500/s | **Not reached.** It breaks down between 30/s and 100/s |
| Money stayed correct under overload | Yes, in every run |

Run it with `perf/loadtest/run.sh` (see the comments at the top of the script).

## What was tested

One transaction is a `POST /api/v1/payments` followed by Stripe's signed
`payment_intent.succeeded` webhook, which then travels outbox → relay → Kafka →
ledger worker and notification service. k6 starts transactions at a fixed rate
whether or not the server keeps up.

**Stripe is faked**: creating a PaymentIntent is a 300 ms pause
(`perf/loadtest/app.py`). These numbers say nothing about Stripe itself.

**Machine**: one laptop (Intel i5-1135G7, 4 cores / 8 threads; Docker given 8 CPUs and
7.6 GB) running k6, the API, Postgres, Redis, Kafka and the workers together, with
other desktop programs open. Repeated runs varied a lot; read the numbers as rough.

## Results

Pass means errors below 1% and create p95 below 1000 ms. "Dropped" are transactions
k6 could not start because earlier ones were still waiting.

### Sustained, 5 minutes, 4 API processes

| Rate | Completed | Dropped | Errors | Create p50 / p95 / p99 | Webhook p95 | Result |
|-----:|----------:|--------:|-------:|------------------------|------------:|--------|
| 25/s | 7,498 | 3 | 0% | 327 / 585 / 1177 ms | 197 ms | pass |
| 30/s | 8,993 | 7 | 0% | 332 / 1010 / 1992 ms | 457 ms | just over the p95 limit |

### Steps of 60 seconds

| API processes | Rate | Completed | Dropped | Errors | Create p95 | Webhook p95 |
|--------------:|-----:|----------:|--------:|-------:|-----------:|------------:|
| 1 | 12/s | 721 | 0 | 0% | 319 ms | 15 ms |
| 1 | 50/s | 2,825 | 175 | 0% | 3.1 s | 2.8 s |
| 1 | 100/s | 3,150 | 2,851 | 0.25% | 13.8 s | 13.4 s |
| 1 | 200/s | 3,746 | 8,255 | 4.9% | 29.9 s | 30.0 s |
| 4 | 50/s | 2,999 | 2 | 0% | 1.0 s | 0.5 s |
| 4 | 100/s | 3,745 | 2,256 | 1.37% | 23.2 s | 20.9 s |
| 4 | 150/s | 5,910 | 3,091 | 0.71% | 19.5 s | 18.9 s |

The errors are `500`s after waiting 30 s for a database connection
(`QueuePool limit of size 5 overflow 10 reached`).

## Where it is limited

1. **A database connection is held while waiting for Stripe.** `POST /payments`
   inserts the payment and only then calls Stripe, inside the same transaction. During
   load, the API's connections sat `idle in transaction` with `INSERT INTO payments` as
   their last statement. A process has 15 connections, so a 300 ms call caps it at
   about 50 payments/s however fast the database is.
2. **One API process is one CPU core.** With the Stripe pause removed, it still failed
   at 50/s: the API process used 97–101% of a core while database connections waited
   for it to send the next statement. Removing limit 1 alone will therefore not be
   enough.
3. **The ledger worker handles one event at a time.** Events queued there (the relay
   and receipts were at zero) and drained at roughly 40–50/s in the overloaded runs.
   Nothing is lost; the ledger is only late.

Not explained: four processes did not give four times the throughput. The cause was not
isolated.

## Correctness

After every run: every succeeded payment had a receipt, no transaction was
unbalanced, no payment was posted twice, and every account balance equalled the sum
of its ledger entries.

## After this run

**Done, not measured again:** Stripe is now called outside the database transaction, and the
payment id is derived from the idempotency key, so a retry sends Stripe identical parameters.
This removes limit 1. The numbers above are from before that change.

**Not done:**

1. Run several API processes (the image starts one).
2. Give the topic several partitions and run several ledger workers. All payments
   update the same account balance rows, which will probably be the next limit.
