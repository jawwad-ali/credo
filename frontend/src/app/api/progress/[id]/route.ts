import { apiGet } from "@/lib/api";
import { isPaymentId } from "@/lib/money-flow";
import { progressOf } from "@/lib/progress";
import type { LedgerEntry, Payment } from "@/lib/types";

/** Polled by the new-payment screen while the webhook and the workers do their part. */
export async function GET(_request: Request, { params }: RouteContext<"/api/progress/[id]">) {
  const { id } = await params;
  if (!isPaymentId(id)) return Response.json({ problem: "Not a payment id." }, { status: 400 });

  const [payment, ledger] = await Promise.all([
    apiGet<Payment>(`/payments/${id}`),
    apiGet<LedgerEntry[]>(`/payments/${id}/ledger`),
  ]);
  if (!payment.ok) return Response.json({ problem: payment.problem }, { status: 502 });
  if (!ledger.ok) return Response.json({ problem: ledger.problem }, { status: 502 });
  return Response.json(progressOf(payment.data.status, ledger.data));
}
