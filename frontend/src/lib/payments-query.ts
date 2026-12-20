import type { PaymentStatus } from "./types";

export const PAGE_SIZE = 20;

/** What the payments page shows, as kept in its URL so it can be linked and reloaded. */
export type PaymentsQuery = { status?: PaymentStatus; cursor?: string };

// Typed as a record so a new status cannot be forgotten here.
const STATUSES: Record<PaymentStatus, true> = {
  created: true,
  authorized: true,
  captured: true,
  succeeded: true,
  failed: true,
  refunded: true,
  partially_refunded: true,
};

/** Reads the URL's parameters, dropping anything the API would reject outright. */
export function parseQuery(params: Record<string, string | string[] | undefined>): PaymentsQuery {
  const { status, cursor } = params;
  return {
    status:
      typeof status === "string" && Object.hasOwn(STATUSES, status)
        ? (status as PaymentStatus)
        : undefined,
    cursor: typeof cursor === "string" && cursor !== "" ? cursor : undefined,
  };
}

function search({ status, cursor }: PaymentsQuery): URLSearchParams {
  const params = new URLSearchParams();
  if (status) params.set("status", status);
  if (cursor) params.set("cursor", cursor);
  return params;
}

export function pageHref(query: PaymentsQuery): string {
  const params = search(query).toString();
  return params ? `/payments?${params}` : "/payments";
}

export function apiPath(query: PaymentsQuery): string {
  const params = search(query);
  params.set("limit", String(PAGE_SIZE));
  return `/payments?${params}`;
}
