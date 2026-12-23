import { CASH_ID, PLATFORM_FEES_ID, STRIPE_FEES_ID, SUSPENSE_ID } from "./account-ids.ts";
import type { LedgerEntry } from "./types";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** Checked before an id from the URL is put into an API path ("../accounts" is not one). */
export function isPaymentId(value: string): boolean {
  return UUID.test(value);
}

const SYSTEM_IDS = new Set([CASH_ID, PLATFORM_FEES_ID, STRIPE_FEES_ID, SUSPENSE_ID]);

function total(entries: readonly LedgerEntry[], matches: (entry: LedgerEntry) => boolean): number {
  return entries.reduce((sum, entry) => (matches(entry) ? sum + entry.amount_minor : sum), 0);
}

/** Where one payment's money went, read from its ledger entries. */
export type Split = {
  paid: number;
  merchant: number;
  platformFee: number;
  /** null while Stripe's fee has not been booked yet, which is not the same as zero. */
  stripeFee: number | null;
  /** What the platform keeps of its fee after Stripe's, or how much it is short. */
  kept: number;
  loss: number;
  /** Money returned to the customer that has not come back. */
  refunded: number;
};

type Kind = "capture" | "stripe-fee" | "refund" | "refund-returned" | "other";

const TITLES: Record<Kind, string> = {
  capture: "Customer’s payment",
  "stripe-fee": "Stripe’s fee",
  refund: "Refund to the customer",
  "refund-returned": "Refund turned down, money back",
  other: "Adjustment",
};

/** What one transaction did, read from its legs. */
function kindOf(legs: readonly LedgerEntry[]): Kind {
  const has = (account: string, direction: LedgerEntry["direction"]) =>
    legs.some((leg) => leg.account_id === account && leg.direction === direction);
  const merchant = (direction: LedgerEntry["direction"]) =>
    legs.some((leg) => !SYSTEM_IDS.has(leg.account_id) && leg.direction === direction);

  if (legs.some((leg) => leg.account_id === STRIPE_FEES_ID)) return "stripe-fee";
  // Only a capture earns the platform its fee.
  if (has(CASH_ID, "debit") && has(PLATFORM_FEES_ID, "credit")) return "capture";
  if (has(CASH_ID, "credit") && merchant("debit")) return "refund";
  if (has(CASH_ID, "debit") && merchant("credit")) return "refund-returned";
  return "other";
}

export function splitOf(entries: readonly LedgerEntry[]): Split | null {
  const groups = [...Map.groupBy(entries, (entry) => entry.transaction_id).values()];
  const of = (kind: Kind) => groups.filter((legs) => kindOf(legs) === kind).flat();
  const captured = of("capture");
  const cash = (e: LedgerEntry) => e.account_id === CASH_ID;

  const paid = total(captured, (e) => cash(e) && e.direction === "debit");
  if (paid === 0) return null; // no money has moved

  const platformFee = total(
    captured,
    (e) => e.account_id === PLATFORM_FEES_ID && e.direction === "credit",
  );
  const booked = entries.some((e) => e.account_id === STRIPE_FEES_ID);
  const stripeFee = total(
    entries,
    (e) => e.account_id === STRIPE_FEES_ID && e.direction === "debit",
  );
  return {
    paid,
    merchant: total(captured, (e) => !SYSTEM_IDS.has(e.account_id) && e.direction === "credit"),
    platformFee,
    stripeFee: booked ? stripeFee : null,
    kept: Math.max(platformFee - stripeFee, 0),
    loss: Math.max(stripeFee - platformFee, 0),
    refunded: total(of("refund"), cash) - total(of("refund-returned"), cash),
  };
}

export type Part = { key: "merchant" | "stripe" | "platform"; label: string; amount: number };

/** The amount paid, cut into segments that always add up to it. */
export function barParts({ merchant, platformFee, stripeFee, kept, loss }: Split): Part[] {
  const parts: Part[] = [{ key: "merchant", label: "Merchant", amount: merchant }];
  if (stripeFee === null) {
    parts.push({ key: "platform", label: "Platform fee", amount: platformFee });
  } else if (loss > 0) {
    // Stripe took the whole fee and more: calling this "Stripe" would understate its charge.
    parts.push({ key: "stripe", label: "Platform fee, all to Stripe", amount: platformFee });
  } else {
    parts.push({ key: "stripe", label: "Stripe", amount: stripeFee });
    parts.push({ key: "platform", label: "Platform keeps", amount: kept });
  }
  return parts;
}

export type Transaction = {
  id: string;
  title: string;
  debits: LedgerEntry[];
  credits: LedgerEntry[];
  debitTotal: number;
  creditTotal: number;
};

/** Groups entries into the transactions that posted them, keeping the API's order. */
export function byTransaction(entries: readonly LedgerEntry[]): Transaction[] {
  const groups = Map.groupBy(entries, (entry) => entry.transaction_id);
  return Array.from(groups, ([id, legs]) => {
    const debits = legs.filter((leg) => leg.direction === "debit");
    const credits = legs.filter((leg) => leg.direction === "credit");
    return {
      id,
      title: TITLES[kindOf(legs)],
      debits,
      credits,
      debitTotal: total(debits, () => true),
      creditTotal: total(credits, () => true),
    };
  });
}
