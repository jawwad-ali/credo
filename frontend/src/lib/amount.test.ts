import assert from "node:assert/strict";
import { test } from "node:test";
import { parseAmount } from "./amount.ts";

const cents = (input: string) => {
  const parsed = parseAmount(input);
  return parsed.ok ? parsed.cents : parsed.problem;
};

test("dollars become exact cents", () => {
  assert.equal(cents("15"), 1500);
  assert.equal(cents("15.5"), 1550);
  assert.equal(cents(" $1,234.56 "), 123456);
  assert.equal(cents("0.50"), 50);
  assert.equal(cents("19.99"), 1999); // 19.99 * 100 is 1998.9999999999998
});

test("anything that could be read two ways is refused", () => {
  for (const input of ["", "abc", "1,50", "15.555", "-5", "1e3", "15.", "1,2345"]) {
    assert.equal(parseAmount(input).ok, false, input);
  }
});

test("Stripe's limits are checked before anything is sent", () => {
  assert.equal(cents("0.49"), "Stripe takes $0.50 or more.");
  assert.equal(cents("999999.99"), 99_999_999);
  assert.equal(cents("1000000"), "Stripe takes $999,999.99 or less.");
});
