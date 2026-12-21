import type { Metadata } from "next";
import { Suspense } from "react";
import { AccountsTable } from "@/components/accounts-table";

export const metadata: Metadata = { title: "Accounts" };

export default function AccountsPage() {
  return (
    <div className="max-w-3xl">
      <h1 className="mb-6 text-title font-semibold">Accounts</h1>
      <Suspense fallback={<p className="text-muted">Loading balances…</p>}>
        <AccountsTable />
      </Suspense>
    </div>
  );
}
