import Link from "next/link";
import { STATUS } from "@/components/payment-rows";
import { pageHref } from "@/lib/payments-query";
import type { PaymentStatus } from "@/lib/types";

// Only the states a payment can reach today; refunds are not built yet.
const CHOICES = [undefined, "created", "succeeded", "failed"] as const;

export function StatusFilter({ current }: { current?: PaymentStatus }) {
  return (
    <nav aria-label="Filter by status" className="mb-4">
      <ul className="flex flex-wrap gap-1">
        {CHOICES.map((status) => (
          <li key={status ?? "all"}>
            <Link
              href={pageHref({ status })}
              aria-current={status === current ? "page" : undefined}
              className="flex min-h-11 items-center rounded-lg border border-transparent px-4 text-sm text-muted hover:text-text aria-[current=page]:border-border aria-[current=page]:bg-surface aria-[current=page]:font-semibold aria-[current=page]:text-primary"
            >
              {status ? STATUS[status].label : "All"}
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}
