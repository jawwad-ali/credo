// One iteration = one transaction: create a payment, then deliver Stripe's signed
// "succeeded" webhook for it. Payments arrive at a fixed RATE per second whether or
// not the server keeps up; ones k6 could not even start show as "dropped".
import { check } from "k6";
import { Counter } from "k6/metrics";
import crypto from "k6/crypto";
import http from "k6/http";

const RATE = Number(__ENV.RATE);

// Counted apart on purpose: 429 is the rate limit doing its job, 5xx is a real failure.
const limited = new Counter("rate_limited_429");
const serverErrors = new Counter("server_errors_5xx");

export const options = {
  scenarios: {
    payments: {
      executor: "constant-arrival-rate",
      rate: RATE,
      timeUnit: "1s",
      duration: __ENV.DURATION || "60s",
      preAllocatedVUs: Math.max(RATE * 2, 20),
      maxVUs: RATE * 10 + 50,
    },
  },
  thresholds: {
    "http_req_duration{name:create}": ["p(95)<1000"],
    "http_req_duration{name:webhook}": ["p(95)<500"],
    server_errors_5xx: ["count==0"],
    dropped_iterations: ["count==0"],
  },
  summaryTrendStats: ["med", "p(95)", "p(99)", "max"],
};

export default function () {
  const key = `load-${__ENV.RUN_ID}-${__VU}-${__ITER}`;
  const created = http.post(
    `${__ENV.BASE_URL}/api/v1/payments`,
    JSON.stringify({
      amount_minor: 1000,
      currency: "USD",
      customer_account_id: "00000000-0000-0000-0000-000000000020",
    }),
    {
      headers: {
        Authorization: `Bearer ${__ENV.API_KEY}`,
        "Content-Type": "application/json",
        "Idempotency-Key": key,
      },
      tags: { name: "create" },
    },
  );
  if (created.status === 429) limited.add(1);
  if (created.status >= 500) serverErrors.add(1);
  if (!check(created, { "payment created": (r) => r.status === 201 })) return;

  const event = JSON.stringify({
    id: `evt_${key}`,
    object: "event",
    type: "payment_intent.succeeded",
    data: { object: { id: created.json("stripe_payment_intent_id") } },
  });
  const timestamp = Math.floor(Date.now() / 1000);
  const signature = crypto.hmac("sha256", __ENV.WEBHOOK_SECRET, `${timestamp}.${event}`, "hex");
  const delivered = http.post(`${__ENV.BASE_URL}/api/v1/webhooks/stripe`, event, {
    headers: { "Stripe-Signature": `t=${timestamp},v1=${signature}` },
    tags: { name: "webhook" },
  });
  check(delivered, { "webhook accepted": (r) => r.status === 200 });
}

export function handleSummary(data) {
  const value = (metric, key) => data.metrics[metric]?.values[key] ?? 0;
  const ms = (metric, key) => `${Math.round(value(metric, key))}ms`;
  const create = "http_req_duration{name:create}";
  const webhook = "http_req_duration{name:webhook}";
  return {
    stdout:
      `RESULT rate=${RATE} done=${value("iterations", "count")}` +
      ` dropped=${value("dropped_iterations", "count")}` +
      ` limited_429=${value("rate_limited_429", "count")} errors_5xx=${value("server_errors_5xx", "count")}` +
      ` create_p50=${ms(create, "med")} create_p95=${ms(create, "p(95)")}` +
      ` create_p99=${ms(create, "p(99)")}` +
      ` webhook_p95=${ms(webhook, "p(95)")}\n`,
  };
}
