import assert from "node:assert/strict";
import { test } from "node:test";
import { summariseBooks, termsOf } from "./books.ts";
import { formatMoney } from "./money.ts";
import type { Account } from "./types.ts";

const account = (suffix: string, type: Account["type"], balance_minor: number): Account => ({
  id: `00000000-0000-0000-0000-0000000000${suffix}`,
  name: suffix,
  type,
  currency: "USD",
  balance_minor,
  updated_at: "2026-12-20T00:00:00Z",
});

// One $15.00 payment: the merchant is owed $14.12, the fee is $0.88, Stripe took $0.74.
const fifteenDollars = [
  account("01", "cash", 1426),
  account("02", "fees", -88),
  account("03", "suspense", 0),
  account("04", "fees", 74),
  account("10", "merchant", -1412),
  account("20", "customer", 0),
];

test("balances read as the equation, with owed and earned money positive", () => {
  assert.deepEqual(summariseBooks(fifteenDollars), {
    currency: "USD",
    cash: 1426,
    owedToMerchants: 1412,
    platformFees: 88,
    stripeFees: 74,
    elsewhere: 0,
    offBy: 0,
  });
});

test("money in suspense is kept visible and the equation still holds", () => {
  const books = summariseBooks([account("01", "cash", 500), account("03", "suspense", -500)]);
  assert.equal(books.elsewhere, -500);
  assert.equal(books.offBy, 0);
  assert.equal(
    books.cash,
    books.owedToMerchants + books.platformFees - books.stripeFees - books.elsewhere,
  );
});

test("a balance that drifted shows up as offBy", () => {
  const drifted = [...fifteenDollars.slice(1), account("01", "cash", 1431)];
  assert.equal(summariseBooks(drifted).offBy, 5);
});

test("no accounts is all zeros, never minus zero", () => {
  const books = summariseBooks([]);
  assert.ok(Object.is(books.owedToMerchants, 0));
  assert.equal(formatMoney(books.platformFees, books.currency), "$0.00");
});

test("money is formatted with the currency's own decimals", () => {
  assert.equal(formatMoney(125000, "USD"), "$1,250.00");
  assert.equal(formatMoney(-5, "USD"), "-$0.05");
  assert.equal(formatMoney(1500, "JPY"), "¥1,500");
});


test("merchants who owe after a refund are named so, with no negative amount", () => {
  // The $15.00 payment refunded in full: the merchant now owes the $0.88 fee.
  const books = summariseBooks([
    account("01", "cash", -74),
    account("02", "fees", -88),
    account("04", "fees", 74),
    account("10", "merchant", 88),
  ]);
  const terms = termsOf(books).map(({ label, amount, sign }) => [sign, label, amount]);
  assert.deepEqual(terms.slice(1), [
    ["equals", "Platform fees", 88],
    ["minus", "Stripe fees", 74],
    ["minus", "Owed by merchants", 88],
  ]);
});
