import { CASH_ID, PLATFORM_FEES_ID, STRIPE_FEES_ID } from "./account-ids.ts";
import type { Account } from "./types";

/**
 * The ledger seen as one equation:
 * cash = owedToMerchants + platformFees - stripeFees - elsewhere + offBy
 */
export type Books = {
  currency: string;
  cash: number;
  owedToMerchants: number;
  platformFees: number;
  stripeFees: number;
  /** Money in any other account (suspense, customers). */
  elsewhere: number;
  /** The sum of every balance: zero while debits equal credits. */
  offBy: number;
};

export function summariseBooks(accounts: readonly Account[]): Books {
  const books: Books = {
    currency: accounts[0]?.currency ?? "USD",
    cash: 0,
    owedToMerchants: 0,
    platformFees: 0,
    stripeFees: 0,
    elsewhere: 0,
    offBy: 0,
  };
  for (const { id, type, balance_minor: balance } of accounts) {
    books.offBy += balance;
    // Money owed or earned is stored negative, so it is subtracted to read positive.
    if (id === CASH_ID) books.cash += balance;
    else if (id === STRIPE_FEES_ID) books.stripeFees += balance;
    else if (id === PLATFORM_FEES_ID) books.platformFees -= balance;
    else if (type === "merchant") books.owedToMerchants -= balance;
    else books.elsewhere += balance;
  }
  return books;
}

export type Term = { label: string; amount: number; sign?: "equals" | "plus" | "minus" };

/**
 * The equation as the overview reads it, with no negative amounts: merchants who
 * owe the platform (after refunds) are named that way and taken off at the end.
 */
export function termsOf(books: Books): Term[] {
  const { cash, owedToMerchants, platformFees, stripeFees, elsewhere } = books;
  const merchantsOwe = owedToMerchants < 0;
  const terms: Term[] = [{ label: "Cash held", amount: cash }];
  if (!merchantsOwe) {
    terms.push({ label: "Owed to merchants", amount: owedToMerchants, sign: "equals" });
  }
  terms.push({ label: "Platform fees", amount: platformFees, sign: merchantsOwe ? "equals" : "plus" });
  terms.push({ label: "Stripe fees", amount: stripeFees, sign: "minus" });
  if (merchantsOwe) {
    terms.push({ label: "Owed by merchants", amount: -owedToMerchants, sign: "minus" });
  }
  if (elsewhere !== 0) {
    const sign = elsewhere > 0 ? "minus" : "plus";
    terms.push({ label: "In other accounts", amount: Math.abs(elsewhere), sign });
  }
  return terms;
}
