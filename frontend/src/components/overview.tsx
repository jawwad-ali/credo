import Link from "next/link";
import { BooksEquation } from "@/components/books-equation";
import { PaymentRows } from "@/components/payment-rows";
import { Problem } from "@/components/problem";
import { apiGet } from "@/lib/api";
import { summariseBooks } from "@/lib/books";
import type { Account, PaymentList } from "@/lib/types";

export async function Overview() {
  // Fetched together, so one outage is reported once.
  const [accounts, payments] = await Promise.all([
    apiGet<Account[]>("/accounts"),
    apiGet<PaymentList>("/payments?limit=8"),
  ]);
  if (!accounts.ok) return <Problem>{accounts.problem}</Problem>;
  if (!payments.ok) return <Problem>{payments.problem}</Problem>;

  return (
    <>
      <BooksEquation books={summariseBooks(accounts.data)} />

      <section aria-labelledby="newest" className="mt-10">
        <div className="mb-2 flex items-baseline justify-between gap-4">
          <h2 id="newest" className="text-xl font-semibold">
            Newest payments
          </h2>
          <Link
            href="/payments"
            className="text-sm text-primary underline underline-offset-4 hover:decoration-2"
          >
            All payments
          </Link>
        </div>
        {payments.data.items.length === 0 ? (
          <p className="text-muted">
            No payments yet.{" "}
            <Link
              href="/new"
              className="text-primary underline underline-offset-4 hover:decoration-2"
            >
              Create a test payment
            </Link>
          </p>
        ) : (
          <>
            <PaymentRows payments={payments.data.items} />
            <p className="mt-2 text-xs text-muted">Times are in UTC.</p>
          </>
        )}
      </section>
    </>
  );
}
