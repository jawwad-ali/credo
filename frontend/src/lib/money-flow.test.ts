import assert from "node:assert/strict";
import { test } from "node:test";
import { CASH_ID, PLATFORM_FEES_ID, STRIPE_FEES_ID } from "./account-ids.ts";
import { barParts, byTransaction, isPaymentId, splitOf } from "./money-flow.ts";
import type { LedgerEntry } from "./types.ts";

const MERCHANT_ID = "00000000-0000-0000-0000-000000000010";

const leg = (
  transaction_id: string,
  account_id: string,
  direction: LedgerEntry["direction"],
  amount_minor: number,
): LedgerEntry => ({
  id: `${transaction_id}-${account_id}-${direction}`,
  transaction_id,
  account_id,
  account_name: account_id,
  direction,
  amount_minor,
  currency: "USD",
});

const capture = (paid: number, fee: number) => [
  leg("capture", CASH_ID, "debit", paid),
  leg("capture", MERCHANT_ID, "credit", paid - fee),
  leg("capture", PLATFORM_FEES_ID, "credit", fee),
];
const stripe = (fee: number) => [
  leg("stripe", STRIPE_FEES_ID, "debit", fee),
  leg("stripe", CASH_ID, "credit", fee),
];

test("a $15.00 payment splits into merchant, Stripe and what the platform keeps", () => {
  assert.deepEqual(splitOf([...capture(1500, 88), ...stripe(74)]), {
    paid: 1500,
    merchant: 1412,
    platformFee: 88,
    stripeFee: 74,
    kept: 14,
    loss: 0,
    refunded: 0,
  });
});

test("a Stripe fee above the platform fee is a loss, not a negative share", () => {
  const split = splitOf([...capture(1000, 69), ...stripe(84)]);
  assert.equal(split?.kept, 0);
  assert.equal(split?.loss, 15);
});

test("the bar adds up to the amount paid, and never shows Stripe charging less", () => {
  const cases = [
    {
      entries: [...capture(1500, 88), ...stripe(74)],
      labels: ["Merchant", "Stripe", "Platform keeps"],
    },
    {
      entries: [...capture(1000, 69), ...stripe(84)],
      labels: ["Merchant", "Platform fee, all to Stripe"],
    },
    { entries: capture(1500, 88), labels: ["Merchant", "Platform fee"] },
  ];
  for (const { entries, labels } of cases) {
    const split = splitOf(entries);
    assert.ok(split);
    const parts = barParts(split);
    assert.deepEqual(
      parts.map((part) => part.label),
      labels,
    );
    assert.equal(
      parts.reduce((sum, part) => sum + part.amount, 0),
      split.paid,
    );
  }
});

test("a fee not booked yet is unknown rather than zero", () => {
  assert.equal(splitOf(capture(1500, 88))?.stripeFee, null);
});

test("nothing captured means there is nothing to split", () => {
  assert.equal(splitOf([]), null);
});

test("each transaction is listed on its own and balances", () => {
  const transactions = byTransaction([...capture(1500, 88), ...stripe(74)]);
  assert.deepEqual(
    transactions.map((t) => [t.title, t.debitTotal, t.creditTotal]),
    [
      ["Customer’s payment", 1500, 1500],
      ["Stripe’s fee", 74, 74],
    ],
  );
});

const refund = (amount: number, id = "refund") => [
  leg(id, MERCHANT_ID, "debit", amount),
  leg(id, CASH_ID, "credit", amount),
];
const returned = (amount: number) => [
  leg("returned", CASH_ID, "debit", amount),
  leg("returned", MERCHANT_ID, "credit", amount),
];

test("refunds are added up and leave the original split alone", () => {
  const split = splitOf([...capture(1500, 88), ...refund(500), ...refund(200, "second")]);
  assert.equal(split?.refunded, 700);
  assert.equal(split?.paid, 1500);
  assert.equal(split?.merchant, 1412);
});

test("a refund the bank turned down is not a second payment", () => {
  const entries = [...capture(1500, 88), ...refund(1500), ...returned(1500)];
  const split = splitOf(entries);
  assert.equal(split?.paid, 1500);
  assert.equal(split?.merchant, 1412);
  assert.equal(split?.refunded, 0);
  assert.deepEqual(
    byTransaction(entries).map((t) => t.title),
    ["Customer’s payment", "Refund to the customer", "Refund turned down, money back"],
  );
});

test("only a real id may reach the API path", () => {
  assert.ok(isPaymentId("3e1e3fdf-1111-2222-3333-444455556666"));
  for (const bad of ["../accounts", "abc", "", "3e1e3fdf-1111-2222-3333-444455556666/ledger"]) {
    assert.equal(isPaymentId(bad), false, bad);
  }
});
