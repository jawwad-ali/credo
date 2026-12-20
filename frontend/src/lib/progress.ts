import { splitOf } from "./money-flow.ts";
import type { LedgerEntry, PaymentStatus } from "./types";

/** How far a confirmed test payment has travelled through the system. */
export type Progress = { status: PaymentStatus; ledger: boolean; fee: boolean };

export type Step = { label: string; done: boolean };

export function progressOf(status: PaymentStatus, entries: readonly LedgerEntry[]): Progress {
  const split = splitOf(entries);
  return { status, ledger: split !== null, fee: split !== null && split.stripeFee !== null };
}

/** The steps after Stripe takes the payment, in the order they happen. */
export function stepsOf({ status, ledger, fee }: Progress): Step[] {
  return [
    { label: "Stripe accepted the payment", done: true },
    { label: "Webhook received", done: status === "succeeded" || ledger },
    { label: "Ledger posted", done: ledger },
    { label: "Stripe’s fee booked", done: fee },
  ];
}
