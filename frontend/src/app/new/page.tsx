import type { Metadata } from "next";

export const metadata: Metadata = { title: "New test payment" };

export default function NewPaymentPage() {
  return (
    <>
      <h1 className="text-title font-semibold">New test payment</h1>
      <p className="mt-4 text-muted">This screen is not built yet.</p>
    </>
  );
}
