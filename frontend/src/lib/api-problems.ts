/** What the dashboard says when the API answers with an error, or not at all. */

export function describeStatus(status: number): string {
  if (status === 401) {
    return "The API rejected the key. CREDO_API_KEY must match the API's API_KEY_HASH.";
  }
  if (status === 400 || status === 422) {
    return "The API did not accept this request. The link may be old or edited.";
  }
  if (status === 409) {
    return "This payment is still being created. Wait a minute, then try again.";
  }
  if (status === 429) {
    return "Too many requests in a short time. Wait a second, then reload.";
  }
  if (status === 502) {
    return "Stripe did not answer. Wait a minute, then try again: it cannot create a second payment.";
  }
  return `The API answered with status ${status}. Check its logs.`;
}

/** For when the request itself failed: the API was too slow, or was not there. */
export function describeNoAnswer(error: unknown, baseUrl: string): string {
  if (error instanceof Error && error.name === "TimeoutError") {
    return "The API took too long to answer. Trying again is safe: the same request does not run twice.";
  }
  return `Cannot reach the API at ${baseUrl}. Check that it is running, then reload.`;
}
