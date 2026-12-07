-- The application's frequent queries, written as the SQL it sends.
-- Run after seed.sql. The lists of 10,000 ids are one day's worth, as in the app.

SELECT array_agg(stripe_payment_intent_id)::text AS intent_ids,
       array_agg(id)::text AS payment_ids
FROM payments
WHERE created_at >= '2026-09-15 00:00+00' AND created_at < '2026-09-16 00:00+00' \gset

-- Intents just past midnight: the few that are not among the day's own payments.
SELECT array_agg(stripe_payment_intent_id)::text AS straggler_ids
FROM (SELECT stripe_payment_intent_id FROM payments
      WHERE created_at >= '2026-09-16 00:00+00' ORDER BY created_at LIMIT 5) AS s \gset

\echo '=== 1-old. reconciliation as one OR query (replaced)'
EXPLAIN (ANALYZE, COSTS OFF)
SELECT * FROM payments
WHERE (created_at >= '2026-09-15 00:00+00' AND created_at < '2026-09-16 00:00+00')
   OR stripe_payment_intent_id = ANY (:'intent_ids'::varchar[]);

\echo '=== 1a. reconciliation: one day of payments'
EXPLAIN (ANALYZE, COSTS OFF)
SELECT * FROM payments
WHERE created_at >= '2026-09-15 00:00+00' AND created_at < '2026-09-16 00:00+00';

\echo '=== 1b. reconciliation: intents not found in the day'
EXPLAIN (ANALYZE, COSTS OFF)
SELECT * FROM payments WHERE stripe_payment_intent_id = ANY (:'straggler_ids'::varchar[]);

\echo '=== 2. reconciliation: ledger totals for that day'
EXPLAIN (ANALYZE, COSTS OFF)
SELECT payment_id, sum(amount_minor) FROM ledger_entries
WHERE payment_id = ANY (:'payment_ids'::uuid[]) AND direction = 'debit'
GROUP BY payment_id;

SELECT id AS one_payment_id FROM payments WHERE stripe_payment_intent_id = 'pi_500000' \gset

\echo '=== 2b. ledger entries of one payment'
EXPLAIN (ANALYZE, COSTS OFF)
SELECT payment_id, sum(amount_minor) FROM ledger_entries
WHERE payment_id = ANY (ARRAY[:'one_payment_id']::uuid[]) AND direction = 'debit'
GROUP BY payment_id;

\echo '=== 3. webhook: find the payment for a Stripe intent'
EXPLAIN (ANALYZE, COSTS OFF)
SELECT * FROM payments WHERE stripe_payment_intent_id = 'pi_500000';

\echo '=== 4. relay: next unpublished events'
EXPLAIN (ANALYZE, COSTS OFF)
SELECT * FROM outbox WHERE published_at IS NULL
ORDER BY created_at LIMIT 100 FOR UPDATE SKIP LOCKED;
