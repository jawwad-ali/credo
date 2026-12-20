/** Shapes the API returns (see app/accounts/schemas.py). */
export type Account = {
  id: string;
  name: string;
  type: "customer" | "merchant" | "fees" | "cash" | "suspense";
  currency: string;
  /** Debits minus credits, in the smallest unit. */
  balance_minor: number;
  updated_at: string;
};
