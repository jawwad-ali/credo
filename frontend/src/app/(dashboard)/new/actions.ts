"use server";

import { DEMO_CUSTOMER_ID } from "@/lib/account-ids";
import { parseAmount } from "@/lib/amount";
import { apiPost } from "@/lib/api";
import { isPaymentId } from "@/lib/money-flow";
import { hasSession } from "@/lib/session";
import type { Payment } from "@/lib/types";

export type Created =
  | { ok: true; paymentId: string; clientSecret: string; amountMinor: number }
  | { ok: false; problem: string; signedOut?: true };

// A Server Action is a public endpoint: anyone can POST to it directly. So it asks for the
// session itself and takes nothing about the arguments on trust.
export async function createTestPayment(
  amount: string,
  reference: string,
  requestKey: string,
): Promise<Created> {
  if (!(await hasSession())) {
    return { ok: false, problem: "Your session has ended. Sign in again.", signedOut: true };
  }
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
