import { Money } from "@/components/money";
import { Problem } from "@/components/problem";
import type { Books } from "@/lib/books";

const SYMBOL = { equals: "=", plus: "+", minus: "−" } as const;

type Term = { label: string; amount: number; sign?: keyof typeof SYMBOL };

function termsOf(books: Books): Term[] {
  const terms: Term[] = [
    { label: "Cash held", amount: books.cash },
    { label: "Owed to merchants", amount: books.owedToMerchants, sign: "equals" },
    { label: "Platform fees", amount: books.platformFees, sign: "plus" },
    { label: "Stripe fees", amount: books.stripeFees, sign: "minus" },
  ];
  if (books.elsewhere !== 0) {
    const sign = books.elsewhere > 0 ? "minus" : "plus";
    terms.push({ label: "In other accounts", amount: Math.abs(books.elsewhere), sign });
  }
  return terms;
}

/** Reads downwards like a receipt on narrow screens, across like a sum on wide ones. */
export function BooksEquation({ books }: { books: Books }) {
  const { currency } = books;
  const margin = books.platformFees - books.stripeFees;
  return (
    <section aria-label="Balances">
      <ul className="flex max-w-md flex-col gap-2 lg:max-w-none lg:flex-row lg:flex-wrap lg:gap-x-6">
        {termsOf(books).map(({ label, amount, sign }) => (
          <li key={label} className="flex items-baseline gap-3 lg:items-start">
            <span
              aria-hidden="true"
              className="w-4 shrink-0 text-xl text-muted lg:w-auto lg:text-figure lg:empty:hidden"
            >
              {sign ? SYMBOL[sign] : null}
            </span>
            <p className="flex flex-1 items-baseline justify-between gap-4 lg:flex-col-reverse lg:items-start lg:gap-0">
              <span className="text-sm text-muted">
                {sign ? <span className="sr-only">{sign} </span> : null}
                {label}
              </span>
              <span className="text-xl font-semibold lg:text-figure">
                <Money amountMinor={amount} currency={currency} column="narrow" />
              </span>
            </p>
          </li>
        ))}
      </ul>

      <div className="mt-5 space-y-1 text-sm">
        {books.offBy === 0 ? (
          <p className="text-success">Debits and credits match.</p>
        ) : (
          <Problem>
            The books are off by{" "}
            <Money amountMinor={Math.abs(books.offBy)} currency={currency} />. Check the ledger
            before trusting these figures.
          </Problem>
        )}
        <p className="text-muted">
          {margin >= 0 ? (
            <>
              After Stripe’s fees, the platform keeps{" "}
              <Money amountMinor={margin} currency={currency} />.
            </>
          ) : (
            <>
              Stripe’s fees are <Money amountMinor={-margin} currency={currency} /> more than the
              platform has earned.
            </>
          )}
        </p>
      </div>
    </section>
  );
}
