import { sealData, unsealData } from "iron-session";

/** "__Host-" makes browsers insist on Secure and Path=/, and refuse a Domain attribute. */
export const SESSION_COOKIE = "__Host-credo_session";
export const SESSION_SECONDS = 8 * 60 * 60;

export const COOKIE_OPTIONS = {
  httpOnly: true, // page scripts cannot read it
  secure: true, // sent over HTTPS only (browsers also allow it on http://localhost)
  sameSite: "lax", // other sites cannot make it ride along on a request
  path: "/",
} as const;

type SessionData = { signedInAt: number };

const CLOCK_SKEW_MS = 60_000;

/** The value of a new session cookie: encrypted and signed, so it cannot be read or edited. */
export function newSession(password: string, now: number = Date.now()): Promise<string> {
  const data: SessionData = { signedInAt: now };
  return sealData(data, { password, ttl: SESSION_SECONDS });
}

/** Whether a cookie value is a session this server made, and it has not run out. */
export async function isSignedIn(
  seal: string | undefined,
  password: string,
  now: number = Date.now(),
): Promise<boolean> {
  if (!seal) return false;
  try {
    const data = await unsealData<Partial<SessionData>>(seal, { password, ttl: SESSION_SECONDS });
    const signedInAt = data.signedInAt;
    if (typeof signedInAt !== "number") return false;
    return now - signedInAt < SESSION_SECONDS * 1000 && signedInAt - now < CLOCK_SKEW_MS;
  } catch {
    return false;
  }
}
