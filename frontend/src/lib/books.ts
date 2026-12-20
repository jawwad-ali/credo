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
