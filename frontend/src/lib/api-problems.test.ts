import assert from "node:assert/strict";
import { test } from "node:test";
import { describeNoAnswer, describeStatus } from "./api-problems.ts";

test("a slow API is not reported as one that is not running", async () => {
  const signal = AbortSignal.timeout(1);
  const timedOut = await new Promise<unknown>((resolve) =>
    signal.addEventListener("abort", () => resolve(signal.reason)),
  );

  assert.match(describeNoAnswer(timedOut, "http://api"), /took too long/);
  assert.match(describeNoAnswer(new TypeError("fetch failed"), "http://api"), /Cannot reach/);
});

test("a silent Stripe is named as the cause", () => {
  assert.match(describeStatus(502), /^Stripe did not answer/);
});
