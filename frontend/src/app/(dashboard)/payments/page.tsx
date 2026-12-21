import type { Metadata } from "next";
import { Suspense } from "react";
import { PaymentsPageBody } from "@/components/payments-page";

export const metadata: Metadata = { title: "Payments" };

export default function PaymentsPage({ searchParams }: PageProps<"/payments">) {
  return (
    <div className="max-w-4xl">
      <h1 className="mb-6 text-title font-semibold">Payments</h1>
      {/* The filter and page come from the URL, known only per request. */}
      <Suspense fallback={<p className="text-muted">Loading payments…</p>}>
        <PaymentsPageBody searchParams={searchParams} />
      </Suspense>
    </div>
  );
}
