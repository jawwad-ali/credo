import { Money } from "@/components/money";
import type { Transaction } from "@/lib/money-flow";
import type { LedgerEntry } from "@/lib/types";

function Side({ title, legs, total }: { title: string; legs: LedgerEntry[]; total: number }) {
  return (
    <div className="flex flex-col">
      <h4 className="border-b border-border pb-1 text-sm text-muted">{title}</h4>
      <ul className="flex-1">
        {legs.map((leg) => (
          <li key={leg.id} className="flex justify-between gap-4 py-2 text-sm">
            <span className="min-w-0 break-words">{leg.account_name}</span>
            <Money amountMinor={leg.amount_minor} currency={leg.currency} column="always" />
          </li>
        ))}
      </ul>
      <p className="flex justify-between gap-4 border-t border-border pt-2 text-sm font-semibold">
        <span>Total</span>
        <Money amountMinor={total} currency={legs[0]?.currency ?? "USD"} column="always" />
      </p>
    </div>
  );
}

/** Debits on the left, credits on the right; on phones one above the other. */
export function Ledger({ transactions }: { transactions: Transaction[] }) {
  return (
    <div className="space-y-8">
      {transactions.map(({ id, title, debits, credits, debitTotal, creditTotal }) => (
        <section key={id} aria-label={title}>
          <h3 className="mb-2 font-medium">{title}</h3>
          <div className="grid gap-4 md:grid-cols-2 md:gap-8">
            <Side title="Debit" legs={debits} total={debitTotal} />
            <Side title="Credit" legs={credits} total={creditTotal} />
          </div>
          {debitTotal === creditTotal ? null : (
            <p role="alert" className="mt-2 text-sm text-danger">
              Debits and credits differ in this transaction.
            </p>
          )}
        </section>
      ))}
    </div>
  );
}
