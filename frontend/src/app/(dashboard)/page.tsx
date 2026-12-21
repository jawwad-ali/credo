import { Suspense } from "react";
import { Overview } from "@/components/overview";

export default function OverviewPage() {
  return (
    <div className="max-w-4xl">
      <h1 className="mb-6 text-title font-semibold">Overview</h1>
      <Suspense fallback={<p className="text-muted">Loading the books…</p>}>
        <Overview />
      </Suspense>
    </div>
  );
}
