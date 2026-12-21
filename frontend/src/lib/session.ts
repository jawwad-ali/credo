import "server-only";
import { cookies } from "next/headers";
import { readAuthConfig } from "./auth-config.ts";
import {
  COOKIE_OPTIONS,
  SESSION_COOKIE,
  SESSION_SECONDS,
  isSignedIn,
  newSession,
} from "./session-core.ts";

/** Whether this request carries a valid session. False too when sign-in is not set up. */
export async function hasSession(): Promise<boolean> {
  const config = readAuthConfig(process.env);
  if (!config.ok) return false;
  const jar = await cookies();
  return isSignedIn(jar.get(SESSION_COOKIE)?.value, config.sessionPassword);
}

export async function startSession(sessionPassword: string): Promise<void> {
  const jar = await cookies();
  // The cookie lives a minute less than the sealed value, so the browser lets go first.
  jar.set(SESSION_COOKIE, await newSession(sessionPassword), {
    ...COOKIE_OPTIONS,
    maxAge: SESSION_SECONDS - 60,
  });
}

export async function endSession(): Promise<void> {
  const jar = await cookies();
  // A "__Host-" cookie is only replaced by a Set-Cookie that is Secure and has Path=/, so
  // the options are repeated. A plain delete would be ignored by the browser.
  jar.set(SESSION_COOKIE, "", { ...COOKIE_OPTIONS, maxAge: 0 });
}
