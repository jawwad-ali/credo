import "server-only";
import { connection } from "next/server";

/** An expected failure comes back as data: thrown messages are hidden in production. */
export type ApiResult<T> = { ok: true; data: T } | { ok: false; problem: string; status?: number };

function describe(status: number): string {
  if (status === 401) {
    return "The API rejected the key. CREDO_API_KEY must match the API's API_KEY_HASH.";
  }
  if (status === 400 || status === 422) {
    return "The API did not accept this request. The link may be old or edited.";
  }
  if (status === 429) {
    return "Too many requests in a short time. Wait a second, then reload.";
  }
  return `The API answered with status ${status}. Check its logs.`;
}

export async function apiGet<T>(path: string): Promise<ApiResult<T>> {
  await connection(); // money data is read per request, never while prerendering

  const { CREDO_API_URL: baseUrl, CREDO_API_KEY: apiKey } = process.env;
  if (!baseUrl || !apiKey) {
    return {
      ok: false,
      problem: "Set CREDO_API_URL and CREDO_API_KEY in .env.local, then restart the dashboard.",
    };
  }

  try {
    const response = await fetch(new URL(`/api/v1${path}`, baseUrl), {
      headers: { Authorization: `Bearer ${apiKey}` },
      signal: AbortSignal.timeout(10_000),
    });
    if (!response.ok) {
      return { ok: false, problem: describe(response.status), status: response.status };
    }
    return { ok: true, data: (await response.json()) as T };
  } catch {
    return {
      ok: false,
      problem: `Cannot reach the API at ${baseUrl}. Check that it is running, then reload.`,
    };
  }
}
