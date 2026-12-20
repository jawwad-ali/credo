import { apiGet } from "@/lib/api";
import type { Account } from "@/lib/types";

export async function ApiStatus() {
  const result = await apiGet<Account[]>("/accounts");
  if (!result.ok) {
    return (
      <p role="alert" className="mt-4 text-danger">
        {result.problem}
      </p>
    );
  }
  return <p className="mt-4 text-success">Connected to the API: {result.data.length} accounts.</p>;
}
