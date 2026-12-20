"use server";

import { DEMO_CUSTOMER_ID } from "@/lib/account-ids";
import { parseAmount } from "@/lib/amount";
import { apiPost } from "@/lib/api";
import { isPaymentId } from "@/lib/money-flow";
import type { Payment } from "@/lib/types";

export type Created =
  | { ok: true; paymentId: string; clientSecret: string; amountMinor: number }
  | { ok: false; problem: string };

// Anyone who can reach the dashboard can call this directly (there is no login yet),
// so nothing about the arguments is taken on trust.
export async function createTestPayment(
  amount: string,
  reference: string,
  requestKey: string,
): Promise<Created> {
  if (typeof amount !== "string" || typeof reference !== "string" || !isPaymentId(requestKey)) {
    return { ok: false, problem: "That request was not understood. Reload the page." };
  }
  const parsed = parseAmount(amount);
  if (!parsed.ok) return parsed;

  const result = await apiPost<Payment & { client_secret: string | null }>(
    "/payments",
    {
      amount_minor: parsed.cents,
      currency: "USD",
      customer_account_id: DEMO_CUSTOMER_ID,
      external_ref: reference.trim().slice(0, 255) || null,
    },
    `dashboard-${requestKey}`,
  );
  if (!result.ok) return { ok: false, problem: result.problem };

  const { id, client_secret: clientSecret, amount_minor: amountMinor } = result.data;
  if (!clientSecret) return { ok: false, problem: "Stripe returned no client secret." };
  return { ok: true, paymentId: id, clientSecret, amountMinor };
}
