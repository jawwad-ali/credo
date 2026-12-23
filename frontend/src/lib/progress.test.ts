import assert from "node:assert/strict";
import { test } from "node:test";
import { CASH_ID, PLATFORM_FEES_ID, STRIPE_FEES_ID } from "./account-ids.ts";
import { progressOf, stepsOf } from "./progress.ts";
import type { LedgerEntry, PaymentStatus } from "./types.ts";

const leg = (
  transaction_id: string,
  account_id: string,
  direction: LedgerEntry["direction"],
): LedgerEntry => ({
  id: `${transaction_id}-${account_id}`,
  transaction_id,
  account_id,
  account_name: "",
  direction,
  amount_minor: 74,
  currency: "USD",
});

// The two transactions as the ledger writes them, cut to the legs that are read.
const capture = [leg("capture", CASH_ID, "debit"), leg("capture", PLATFORM_FEES_ID, "credit")];
const stripeFee = [leg("fee", STRIPE_FEES_ID, "debit"), leg("fee", CASH_ID, "credit")];

const done = (status: PaymentStatus, entries: LedgerEntry[]) =>
  stepsOf(progressOf(status, entries)).map((step) => step.done);

test("the steps tick off in order as the payment travels", () => {
  assert.deepEqual(done("created", []), [true, false, false, false]);
  assert.deepEqual(done("succeeded", []), [true, true, false, false]);
  assert.deepEqual(done("succeeded", capture), [true, true, true, false]);
  assert.deepEqual(done("succeeded", [...capture, ...stripeFee]), [true, true, true, true]);
});
