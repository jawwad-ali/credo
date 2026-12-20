-- 1,000,000 payments spread evenly over 100 days (10,000 a day), their ledger
-- entries, and an outbox where all but the newest 100 events are published.
-- For a THROWAWAY database only.

INSERT INTO payments (id, amount_minor, currency, status, stripe_payment_intent_id,
                      customer_account_id, created_at)
SELECT gen_random_uuid(), 1000, 'USD', 'succeeded', 'pi_' || n,
       '00000000-0000-0000-0000-000000000020',
       timestamptz '2026-08-01 00:00+00' + n * interval '8.64 seconds'
FROM generate_series(0, 999999) AS n;

INSERT INTO ledger_entries (id, transaction_id, account_id, direction, amount_minor,
                            currency, payment_id, created_at)
SELECT gen_random_uuid(), p.id, leg.account_id::uuid, leg.direction::ledger_direction,
       leg.amount_minor, 'USD', p.id, p.created_at
FROM payments p
CROSS JOIN (VALUES
    ('00000000-0000-0000-0000-000000000001', 'debit', 1000),
    ('00000000-0000-0000-0000-000000000010', 'credit', 931),
    ('00000000-0000-0000-0000-000000000002', 'credit', 69)
) AS leg (account_id, direction, amount_minor);

INSERT INTO outbox (id, aggregate_id, topic, event_type, payload, created_at, published_at)
SELECT gen_random_uuid(), p.id, 'payments.events', 'PaymentSucceeded', '{}'::jsonb,
       p.created_at,
       CASE WHEN p.created_at < timestamptz '2026-11-08 23:45+00' THEN p.created_at END
FROM payments p;

VACUUM ANALYZE;
