#!/usr/bin/env bash
# Load test the whole payment pipeline in a throwaway stack, then remove it.
#
#   perf/loadtest/run.sh "12 50 100 200"     # payments per second, one run each
#   WORKERS=4 DURATION=5m perf/loadtest/run.sh "100"
set -euo pipefail
cd "$(dirname "$0")/../.."

rates="${1:-12 50 100 200}"
export LOADTEST_KEY_HASH
LOADTEST_KEY_HASH=$(printf 'loadtest-key' | sha256sum | cut -d' ' -f1)

dc() { docker compose -p credo-load -f docker-compose.yml -f perf/loadtest/compose.yml "$@"; }
query() { dc exec -T postgres psql -U payments -d payments -tAc "$1"; }
trap 'dc --profile loadtest down -v --rmi local >/dev/null 2>&1' EXIT

dc up -d --wait --build app relay ledger-worker notification-service >/dev/null 2>&1
echo "stack up: ${WORKERS:-1} API worker(s), fake Stripe ${FAKE_STRIPE_LATENCY_MS:-300}ms"

# Succeeded payments whose ledger entries or receipt are not written yet.
behind="SELECT count(*) FROM payments AS p WHERE p.status = 'succeeded' AND (
    NOT EXISTS (SELECT 1 FROM ledger_entries AS l WHERE l.payment_id = p.id)
    OR NOT EXISTS (SELECT 1 FROM notifications AS n WHERE n.payment_id = p.id))"

for rate in $rates; do
    # k6 exits non-zero when a threshold fails; that is a result, not a crash.
    { dc --profile loadtest run --rm -T -e RATE="$rate" -e RUN_ID="r$rate-$$" k6 2>/dev/null || true; } \
        | grep RESULT || echo "RESULT rate=$rate missing (k6 did not finish)"
    stopped=$(date +%s)
    # Where the queue is: not yet on Kafka, not yet in the ledger, no receipt yet.
    queued=$(query "SELECT
        'relay=' || (SELECT count(*) FROM outbox WHERE published_at IS NULL)
        || ' ledger=' || (SELECT count(*) FROM payments AS p WHERE p.status = 'succeeded'
            AND NOT EXISTS (SELECT 1 FROM ledger_entries AS l WHERE l.payment_id = p.id))
        || ' receipts=' || (SELECT count(*) FROM payments AS p WHERE p.status = 'succeeded'
            AND NOT EXISTS (SELECT 1 FROM notifications AS n WHERE n.payment_id = p.id))")
    while [ "$(query "$behind")" != "0" ]; do
        if (($(date +%s) - stopped > 900)); then echo "pipeline did not catch up"; exit 1; fi
        sleep 2
    done
    echo "  queued when load stopped: $queued; all done $(($(date +%s) - stopped))s later"
done

echo "--- correctness after load"
dc exec -T postgres psql -U payments -d payments < perf/loadtest/check.sql
