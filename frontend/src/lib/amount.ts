/** Stripe's smallest and largest charge in US dollars, in cents. */
export const MIN_CENTS = 50;
export const MAX_CENTS = 99_999_999;

export type ParsedAmount = { ok: true; cents: number } | { ok: false; problem: string };

// Whole dollars, then at most two decimals. Commas only as thousands separators, so
// "1,50" (one and a half, in some countries) is refused instead of read as 150.
const DOLLARS = /^\$?\s*(\d+|\d{1,3}(?:,\d{3})+)(?:\.(\d{1,2}))?$/;

/** What a person typed, as whole cents. Digits are joined, never multiplied as decimals. */
export function parseAmount(input: string): ParsedAmount {
  const match = DOLLARS.exec(input.trim());
  if (!match) return { ok: false, problem: "Enter dollars and cents, like 15 or 15.50." };

  const cents = Number(match[1].replaceAll(",", "") + (match[2] ?? "").padEnd(2, "0"));
  if (cents < MIN_CENTS) return { ok: false, problem: "Stripe takes $0.50 or more." };
  if (cents > MAX_CENTS) return { ok: false, problem: "Stripe takes $999,999.99 or less." };
  return { ok: true, cents };
}
