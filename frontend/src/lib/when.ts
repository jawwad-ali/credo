const WHEN = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  hour: "2-digit",
  minute: "2-digit",
  timeZone: "UTC",
});

/** UTC, so an operator and the reconciliation job agree on which day it was. */
export function formatWhen(isoDate: string): string {
  return WHEN.format(new Date(isoDate));
}
