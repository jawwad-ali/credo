import Link from "next/link";
import { PaymentRows, STATUS } from "@/components/payment-rows";
import { Problem } from "@/components/problem";
import { StatusFilter } from "@/components/status-filter";
import { apiGet } from "@/lib/api";
import { apiPath, pageHref, parseQuery, type PaymentsQuery } from "@/lib/payments-query";
import type { PaymentList } from "@/lib/types";

const TEXT_LINK = "text-sm text-primary underline underline-offset-4 hover:decoration-2";
const PAGE_LINK =
  "flex min-h-11 items-center rounded-lg border border-border bg-surface px-4 text-sm font-medium hover:border-primary";

function Empty({ query }: { query: PaymentsQuery }) {
  if (query.status || query.cursor) {
    const what = query.status ? STATUS[query.status].label.toLowerCase() : "older";
    return (
      <p className="text-muted">
        No {what} payments.{" "}
        <Link href="/payments" className={TEXT_LINK}>
          Show all payments
        </Link>
      </p>
    );
  }
  return (
    <p className="text-muted">
      No payments yet.{" "}
      <Link href="/new" className={TEXT_LINK}>
        Create a test payment
      </Link>
    </p>
  );
}

async function Results({ query }: { query: PaymentsQuery }) {
  const result = await apiGet<PaymentList>(apiPath(query));
  if (!result.ok) {
    return (
      <div className="space-y-3">
        <Problem>{result.problem}</Problem>
        {/* An old or edited link is the likely cause; this gets past it. */}
        <Link href="/payments" className={TEXT_LINK}>
          Show the newest payments
        </Link>
      </div>
    );
  }

  const { items, next_cursor: next } = result.data;
  if (items.length === 0) return <Empty query={query} />;

  return (
    <>
      <PaymentRows payments={items} />
      <div className="mt-4 flex flex-wrap items-center justify-between gap-4">
        <p className="text-xs text-muted">Times are in UTC.</p>
        <div className="flex gap-2">
          {query.cursor ? (
            <Link href={pageHref({ status: query.status })} className={PAGE_LINK}>
              Back to newest
            </Link>
          ) : null}
          {next ? (
            <Link href={pageHref({ status: query.status, cursor: next })} className={PAGE_LINK}>
              Older payments
            </Link>
          ) : null}
        </div>
      </div>
    </>
  );
}

export async function PaymentsPageBody({
  searchParams,
}: {
  searchParams: PageProps<"/payments">["searchParams"];
}) {
  const query = parseQuery(await searchParams);
  return (
    <>
      <StatusFilter current={query.status} />
      <Results query={query} />
    </>
  );
}
