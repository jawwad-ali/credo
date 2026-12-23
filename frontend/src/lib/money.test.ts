import assert from "node:assert/strict";
import { test } from "node:test";
import { formatMoney } from "./money.ts";

test("a stored amount reads as money, whatever the currency counts in", () => {
  // Intl puts a non-breaking space between a currency code and the number.
  const shown = (amount: number, currency: string) =>
    formatMoney(amount, currency).replaceAll("\u00a0", " ");

  assert.equal(shown(150000, "USD"), "$1,500.00");
  assert.equal(shown(150000, "PKR"), "PKR 1,500.00"); // paisa, not whole rupees
  assert.equal(shown(150000, "JPY"), "¥150,000"); // no smaller unit
  assert.equal(shown(150000, "KWD"), "KWD 150.000"); // thousandths
  assert.equal(shown(500, "ISK"), "ISK 5.00"); // Stripe counts it in hundredths
});
