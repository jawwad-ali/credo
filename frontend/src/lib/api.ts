import "server-only";
import { connection } from "next/server";
import { describeNoAnswer, describeStatus } from "@/lib/api-problems";
import { hasSession } from "@/lib/session";

/** An expected failure comes back as data: thrown messages are hidden in production. */
export type ApiResult<T> = { ok: true; data: T } | { ok: false; problem: string; status?: number };

async function request<T>(path: string, init: RequestInit): Promise<ApiResult<T>> {
  // The only place the API key is used, so the only place that has to ask: no session, no key.
  if (!(await hasSession())) {
    return { ok: false, problem: "Your session has ended. Sign in again.", status: 401 };
  }

  const { CREDO_API_URL: baseUrl, CREDO_API_KEY: apiKey } = process.env;
  if (!baseUrl || !apiKey) {
    return {
      ok: false,
      problem: "Set CREDO_API_URL and CREDO_API_KEY in .env.local, then restart the dashboard.",
    };
  }

  try {
    const response = await fetch(new URL(`/api/v1${path}`, baseUrl), {
      ...init,
      headers: { ...init.headers, Authorization: `Bearer ${apiKey}` },
      // Longer than the API waits for Stripe (about 20 s), so its answer is heard.
      signal: AbortSignal.timeout(25_000),
    });
    if (!response.ok) {
      return { ok: false, problem: describeStatus(response.status), status: response.status };
    }
    return { ok: true, data: (await response.json()) as T };
  } catch (error) {
    return { ok: false, problem: describeNoAnswer(error, baseUrl) };
  }
}

export async function apiGet<T>(path: string): Promise<ApiResult<T>> {
  await connection(); // money data is read per request, never while prerendering
  return request<T>(path, {});
}

/** The API runs a repeat of the same Idempotency-Key once, so a retry cannot pay twice. */
export function apiPost<T>(path: string, body: unknown, idempotencyKey: string) {
  return request<T>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json", "Idempotency-Key": idempotencyKey },
    body: JSON.stringify(body),
  });
}
