import assert from "node:assert/strict";
import { test } from "node:test";
import { trialBalance } from "./trial-balance.ts";
import type { Account } from "./types.ts";

const account = (suffix: string, type: Account["type"], balance_minor: number): Account => ({
  id: `00000000-0000-0000-0000-0000000000${suffix}`,
  name: `account ${suffix}`,
  type,
  currency: "USD",
  balance_minor,
  updated_at: "2026-12-20T00:00:00Z",
});

// In the API's order (by id), after one $15.00 payment and Stripe's fee.
const accounts = [
  account("01", "cash", 1426),
  account("02", "fees", -88),
  account("03", "suspense", 0),
  account("04", "fees", 74),
  account("10", "merchant", -1412),
  account("20", "customer", 0),
];

const sides = (list: readonly Account[]) =>
  trialBalance(list).lines.map((line) => [line.id.slice(-2), line.debit, line.credit]);

test("every account sits on one side, never as a negative amount", () => {
  assert.deepEqual(sides(accounts), [
    ["01", 1426, null],
    ["10", null, 1412],
    ["02", null, 88],
    ["04", 74, null],
    ["03", 0, null],
    ["20", 0, null],
  ]);
});

test("the two columns total the same when the books balance, and differ when not", () => {
  const { debitTotal, creditTotal } = trialBalance(accounts);
  assert.equal(debitTotal, 1500);
  assert.equal(creditTotal, 1500);

  const drifted = trialBalance([account("01", "cash", 1431), ...accounts.slice(1)]);
  assert.equal(drifted.debitTotal - drifted.creditTotal, 5);
});

test("an empty merchant account is listed on the credit side", () => {
  assert.deepEqual(sides([account("10", "merchant", 0)]), [["10", null, 0]]);
});

test("the meaning follows which way the money is owed", () => {
  const meaning = (a: Account) => trialBalance([a]).lines[0]?.meaning;
  assert.equal(meaning(account("10", "merchant", -5)), "Owed to this merchant");
  assert.equal(meaning(account("10", "merchant", 5)), "This merchant owes the platform");
  assert.equal(meaning(account("20", "customer", -5)), "Owed back to this customer");
});
