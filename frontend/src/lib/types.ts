/** Shapes the API returns (see the schemas.py files under app/). */
export type Account = {
  id: string;
  name: string;
  type: "customer" | "merchant" | "fees" | "cash" | "suspense";
  currency: string;
  /** Debits minus credits, in the smallest unit. */
  balance_minor: number;
  updated_at: string;
};

export type PaymentStatus =
  | "created"
  | "authorized"
  | "captured"
  | "succeeded"
  | "failed"
  | "refunded"
  | "partially_refunded";

export type Payment = {
  id: string;
  status: PaymentStatus;
  amount_minor: number;
  currency: string;
  external_ref: string | null;
  stripe_payment_intent_id: string | null;
  created_at: string;
};

export type LedgerEntry = {
  id: string;
  transaction_id: string;
  account_id: string;
  account_name: string;
  direction: "debit" | "credit";
  amount_minor: number;
  currency: string;
};

export type PaymentList = { items: Payment[]; next_cursor: string | null };
