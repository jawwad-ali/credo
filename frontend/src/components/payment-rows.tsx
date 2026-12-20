import Link from "next/link";
import { Money } from "@/components/money";
import type { Payment, PaymentStatus } from "@/lib/types";
import { formatWhen } from "@/lib/when";

/** Status is said in words; the colour only repeats it. */
export const STATUS: Record<PaymentStatus, { label: string; colour: string }> = {
  created: { label: "Created", colour: "text-waiting" },
  authorized: { label: "Authorized", colour: "text-waiting" },
  captured: { label: "Captured", colour: "text-waiting" },
  succeeded: { label: "Succeeded", colour: "text-success" },
  failed: { label: "Failed", colour: "text-danger" },
  refunded: { label: "Refunded", colour: "text-muted" },
  partially_refunded: { label: "Partly refunded", colour: "text-muted" },
};

/** Two lines per payment on phones, one line with four columns from tablet width. */
export function PaymentRows({ payments }: { payments: Payment[] }) {
  return (
    <ul className="border-t border-border">
      {payments.map((payment) => (
        <li key={payment.id} className="border-b border-border">
          <Link
            href={`/payments/${payment.id}`}
            className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 py-3 hover:bg-surface md:grid-cols-[9rem_minmax(0,1fr)_8rem_9rem]"
          >
            <span
              className={`text-sm font-medium md:col-start-3 md:row-start-1 ${STATUS[payment.status].colour}`}
            >
              {STATUS[payment.status].label}
            </span>
            <span className="col-start-2 row-span-2 row-start-1 justify-self-end font-medium md:col-start-4 md:row-span-1">
              <Money
                amountMinor={payment.amount_minor}
                currency={payment.currency}
                column="always"
              />
            </span>
            <time
              dateTime={payment.created_at}
              className="row-start-2 text-sm text-muted md:col-start-1 md:row-start-1"
            >
              {formatWhen(payment.created_at)}
            </time>
            <span
              translate="no"
              className="hidden truncate text-sm text-muted md:col-start-2 md:row-start-1 md:block"
            >
              {payment.external_ref ?? payment.id.slice(0, 8)}
            </span>
          </Link>
        </li>
      ))}
    </ul>
  );
}
