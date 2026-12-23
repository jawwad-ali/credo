import { Money } from "@/components/money";
import { barParts, type Part, type Split } from "@/lib/money-flow";

const COLOUR: Record<Part["key"], string> = {
  merchant: "bg-split-merchant",
  stripe: "bg-split-stripe",
  platform: "bg-split-platform",
};

/** The whole bar is the amount paid. The list under it carries the same figures as text. */
export function SplitBar({ split, currency }: { split: Split; currency: string }) {
  const parts = barParts(split);
  return (
    <>
      <div aria-hidden="true" className="fill-in flex h-4 gap-0.5 overflow-hidden rounded-lg">
        {parts.map(({ key, label, amount }) =>
          amount > 0 ? (
            <span
              key={label}
              className={`min-w-1 basis-0 ${COLOUR[key]}`}
              style={{ flexGrow: amount }}
            />
          ) : null,
        )}
      </div>
      <ul className="mt-3 flex flex-col gap-1 md:flex-row md:gap-8">
        {parts.map(({ key, label, amount }) => (
          <li key={label} className="flex items-center gap-2 text-sm">
            <span aria-hidden="true" className={`size-3 shrink-0 rounded-sm ${COLOUR[key]}`} />
            <span className="text-muted">{label}</span>
            <span className="ml-auto font-semibold md:ml-0">
              <Money amountMinor={amount} currency={currency} />
            </span>
          </li>
        ))}
      </ul>
      {split.refunded > 0 ? (
        <p className="mt-3 text-sm text-muted">
          <Money amountMinor={split.refunded} currency={currency} /> has been refunded to the
          customer. It comes out of the merchant’s balance, and the fees are not returned.
        </p>
      ) : null}
      {split.loss > 0 ? (
        <p className="mt-3 text-sm text-danger">
          Stripe charged <Money amountMinor={split.stripeFee ?? 0} currency={currency} />, more than
          the platform fee: the platform lost <Money amountMinor={split.loss} currency={currency} />{" "}
          on this payment.
        </p>
      ) : null}
      {split.stripeFee === null ? (
        <p className="mt-3 text-sm text-waiting">
          Stripe’s fee is not in the ledger yet. It usually arrives within seconds.
        </p>
      ) : null}
    </>
  );
}
