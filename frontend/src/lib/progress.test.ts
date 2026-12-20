import assert from "node:assert/strict";
import { test } from "node:test";
import { CASH_ID, STRIPE_FEES_ID } from "./account-ids.ts";
import { progressOf, stepsOf } from "./progress.ts";
import type { LedgerEntry, PaymentStatus } from "./types.ts";

const debit = (account_id: string): LedgerEntry => ({
  id: account_id,
  transaction_id: "t",
  account_id,
  account_name: "",
  direction: "debit",
  amount_minor: 74,
  currency: "USD",
});

const done = (status: PaymentStatus, entries: LedgerEntry[]) =>
  stepsOf(progressOf(status, entries)).map((step) => step.done);

test("the steps tick off in order as the payment travels", () => {
  assert.deepEqual(done("created", []), [true, false, false, false]);
  assert.deepEqual(done("succeeded", []), [true, true, false, false]);
  assert.deepEqual(done("succeeded", [debit(CASH_ID)]), [true, true, true, false]);
  assert.deepEqual(done("succeeded", [debit(CASH_ID), debit(STRIPE_FEES_ID)]), [
    true,
    true,
    true,
    true,
  ]);
});
