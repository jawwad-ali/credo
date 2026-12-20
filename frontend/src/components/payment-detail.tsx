import Link from "next/link";
import { Ledger } from "@/components/ledger";
import { Money } from "@/components/money";
import { STATUS } from "@/components/payment-rows";
import { Problem } from "@/components/problem";
import { SplitBar } from "@/components/split-bar";
import { apiGet } from "@/lib/api";
import { byTransaction, isPaymentId, splitOf } from "@/lib/money-flow";
import type { LedgerEntry, Payment, PaymentStatus } from "@/lib/types";
import { formatWhen } from "@/lib/when";

/** Why a payment has no ledger entries, which depends on where it got to. */
function noEntries(status: PaymentStatus): string {
  if (status === "failed") return "This payment failed, so no money moved.";
  if (status === "succeeded") {
    return "The ledger has not recorded this payment yet. Reload in a few seconds.";
  }
  return "No money has moved. The ledger gets entries once Stripe confirms the payment.";
}

function NotFound() {
  return <Problem>There is no payment with this id.</Problem>;
}

export async function PaymentDetail({ params }: { params: PageProps<"/payments/[id]">["params"] }) {
  const { id } = await params;
  if (!isPaymentId(id)) return <NotFound />;

  const [payment, ledger] = await Promise.all([
    apiGet<Payment>(`/payments/${id}`),
    apiGet<LedgerEntry[]>(`/payments/${id}/ledger`),
  ]);
  if (!payment.ok)
    return payment.status === 404 ? <NotFound /> : <Problem>{payment.problem}</Problem>;
  if (!ledger.ok) return <Problem>{ledger.problem}</Problem>;

  const { amount_minor: amount, currency, status, created_at: createdAt } = payment.data;
  const split = splitOf(ledger.data);
  return (
    <>
      <h1 className="text-figure font-semibold">
        <Money amountMinor={amount} currency={currency} />
      </h1>
      <p className="flex flex-wrap items-baseline gap-x-4">
        <span className={`font-medium ${STATUS[status].colour}`}>{STATUS[status].label}</span>
        <time dateTime={createdAt} className="text-sm text-muted">
          {formatWhen(createdAt)} UTC
        </time>
      </p>

      <dl className="mt-5 grid gap-x-6 gap-y-1 text-sm md:grid-cols-[auto_minmax(0,1fr)]">
        {[
          ["Reference", payment.data.external_ref],
          ["Payment id", payment.data.id],
          ["Stripe PaymentIntent", payment.data.stripe_payment_intent_id],
        ].map(([label, value]) =>
          value ? (
            <div key={label} className="contents">
              <dt className="text-muted max-md:mt-2">{label}</dt>
              <dd translate="no" className="break-all">
                {value}
              </dd>
            </div>
          ) : null,
        )}
      </dl>

      {split ? (
        <>
          <h2 className="mt-10 mb-3 text-xl font-semibold">Where it went</h2>
          <SplitBar split={split} currency={currency} />
          <h2 className="mt-10 mb-3 text-xl font-semibold">Ledger</h2>
          <Ledger transactions={byTransaction(ledger.data)} />
        </>
      ) : (
        <p className="mt-10 text-muted">{noEntries(status)}</p>
      )}

      <p className="mt-10">
        <Link
          href="/"
          className="text-sm text-primary underline underline-offset-4 hover:decoration-2"
        >
          See the platform’s balances
        </Link>
      </p>
    </>
  );
}
