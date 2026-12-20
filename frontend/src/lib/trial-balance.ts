import { CASH_ID, PLATFORM_FEES_ID, STRIPE_FEES_ID, SUSPENSE_ID } from "./account-ids.ts";
import type { Account } from "./types";

/** One account's balance on the side it falls, the way a trial balance lists it. */
export type Line = {
  id: string;
  name: string;
  meaning: string;
  currency: string;
  debit: number | null;
  credit: number | null;
};

export type TrialBalance = {
  lines: Line[];
  currency: string;
  debitTotal: number;
  creditTotal: number;
};

// Same reading order as the overview's equation: cash, merchants, fees, the rest.
function rank({ id, type }: Account): number {
  if (id === CASH_ID) return 0;
  if (type === "merchant") return 1;
  if (id === PLATFORM_FEES_ID) return 2;
  if (id === STRIPE_FEES_ID) return 3;
  return id === SUSPENSE_ID ? 4 : 5;
}

/** Whose money the balance is, in words. */
function meaningOf({ id, type, balance_minor: balance }: Account): string {
  if (id === CASH_ID) return "Money the platform holds";
  if (id === PLATFORM_FEES_ID) return "Fees the platform has earned";
  if (id === STRIPE_FEES_ID) return "What Stripe has kept";
  if (id === SUSPENSE_ID) return "Money not yet matched to anyone";
  if (type === "merchant") {
    return balance > 0 ? "This merchant owes the platform" : "Owed to this merchant";
  }
  if (balance === 0) return "Nothing outstanding";
  return balance > 0 ? "This customer owes the platform" : "Owed back to this customer";
}

/** An empty account is listed on the side its balance would normally be. */
function normallyCredit({ id, type }: Account): boolean {
  return id === PLATFORM_FEES_ID || type === "merchant";
}

export function trialBalance(accounts: readonly Account[]): TrialBalance {
  const lines = accounts
    .toSorted((a, b) => rank(a) - rank(b) || a.name.localeCompare(b.name))
    .map((account): Line => {
      const balance = account.balance_minor;
      const credit = balance < 0 || (balance === 0 && normallyCredit(account));
      const amount = Math.abs(balance);
      return {
        id: account.id,
        name: account.name,
        meaning: meaningOf(account),
        currency: account.currency,
        debit: credit ? null : amount,
        credit: credit ? amount : null,
      };
    });
  return {
    lines,
    currency: accounts[0]?.currency ?? "USD",
    debitTotal: lines.reduce((sum, line) => sum + (line.debit ?? 0), 0),
    creditTotal: lines.reduce((sum, line) => sum + (line.credit ?? 0), 0),
  };
}
