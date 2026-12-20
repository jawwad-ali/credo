import { Suspense } from "react";
import { ApiStatus } from "@/components/api-status";

export default function OverviewPage() {
  return (
    <>
      <h1 className="text-title font-semibold">Overview</h1>
      <Suspense fallback={<p className="mt-4 text-muted">Checking the API…</p>}>
        <ApiStatus />
      </Suspense>
    </>
  );
}
