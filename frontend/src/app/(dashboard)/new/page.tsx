import type { Metadata } from "next";
import { connection } from "next/server";
import { Suspense } from "react";
import { NewPayment } from "@/components/new-payment/new-payment";
import { Problem } from "@/components/problem";

export const metadata: Metadata = { title: "New test payment" };

async function TestPaymentForm() {
  await connection(); // the key is read when the page is asked for, not when it is built
  const key = process.env.STRIPE_PUBLISHABLE_KEY;
  // Checked on the server, so a secret or live key pasted here never reaches the browser.
  if (!key?.startsWith("pk_test_")) {
    return (
      <Problem>
        Set STRIPE_PUBLISHABLE_KEY in .env.local to your Stripe test publishable key (it starts with
        pk_test_), then restart the dashboard.
      </Problem>
    );
  }
  return <NewPayment publishableKey={key} />;
}

export default function NewPaymentPage() {
  return (
    <div className="max-w-md">
      <h1 className="mb-6 text-title font-semibold">New test payment</h1>
      <Suspense fallback={<p className="text-muted">Loading the form…</p>}>
        <TestPaymentForm />
      </Suspense>
    </div>
  );
}
