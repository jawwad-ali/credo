import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";
import { PaymentDetail } from "@/components/payment-detail";

export const metadata: Metadata = { title: "Payment" };

export default function PaymentPage({ params }: PageProps<"/payments/[id]">) {
  return (
    <div className="max-w-3xl">
      <Link
        href="/payments"
        className="mb-4 inline-flex min-h-11 items-center text-sm text-primary underline underline-offset-4 hover:decoration-2"
      >
        All payments
      </Link>
      {/* The id comes from the URL, known only per request. */}
      <Suspense fallback={<p className="text-muted">Loading the payment…</p>}>
        <PaymentDetail params={params} />
      </Suspense>
    </div>
  );
}
