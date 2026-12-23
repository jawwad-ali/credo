// Currencies with no smaller unit, as Stripe counts them (docs.stripe.com/currencies).
// ISK and UGX are left out on purpose: Stripe still counts them in hundredths.
const ZERO_DECIMAL = new Set(
  "BIF CLP DJF GNF JPY KMF KRW MGA PYG RWF VND VUV XAF XOF XPF".split(" "),
);

/**
 * How many places a stored amount has. Intl alone is no guide: it shows PKR with no
 * decimals, while a stored PKR amount is in paisa, so it would read 100 times too big.
 */
function decimalsOf(currency: string): number {
  if (ZERO_DECIMAL.has(currency)) return 0;
  const usual = new Intl.NumberFormat("en-US", { style: "currency", currency });
  // At least two; the dinars have three.
  return Math.max(usual.resolvedOptions().maximumFractionDigits ?? 2, 2);
}

/** Amounts arrive as whole numbers of the smallest unit: 1500 USD is $15.00. */
export function formatMoney(amountMinor: number, currency: string): string {
  const decimals = decimalsOf(currency);
  const format = new Intl.NumberFormat("en-US", {
    style: "currency",
    currency,
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
  return format.format(amountMinor / 10 ** decimals);
}
