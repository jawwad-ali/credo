-- Money must still be right after the load. Every "bad" number should be 0.
SELECT
    (SELECT count(*) FROM payments WHERE status = 'succeeded') AS succeeded,
    (SELECT count(*) FROM notifications) AS receipts,
    (SELECT count(*) FROM (
        SELECT transaction_id FROM ledger_entries GROUP BY transaction_id
        HAVING sum(CASE WHEN direction = 'debit' THEN amount_minor
                        ELSE -amount_minor END) <> 0) AS t) AS bad_unbalanced,
    (SELECT count(*) FROM (
        SELECT payment_id FROM ledger_entries GROUP BY payment_id
        HAVING count(*) <> 3) AS t) AS bad_posted_twice,
    (SELECT count(*) FROM account_balances AS b
     WHERE b.balance_minor <> (
        SELECT coalesce(sum(CASE WHEN direction = 'debit' THEN amount_minor
                                 ELSE -amount_minor END), 0)
        FROM ledger_entries AS l WHERE l.account_id = b.account_id)) AS bad_balances;
