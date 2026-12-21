import { HASH_FORMAT } from "./password.ts";

/** iron-session refuses anything shorter. */
export const SESSION_PASSWORD_MIN = 32;

export const NOT_SET_UP =
  "Sign-in is not set up on this server. Set DASHBOARD_PASSWORD_HASH and SESSION_PASSWORD (npm run set-password makes both), then restart the dashboard.";

export type AuthConfig =
  | { ok: true; passwordHash: string; sessionPassword: string }
  /** Not set up, or set up wrongly. Nobody can sign in, and nobody is let in either. */
  | { ok: false };

export function readAuthConfig(env: Record<string, string | undefined>): AuthConfig {
  const passwordHash = env.DASHBOARD_PASSWORD_HASH?.trim();
  const sessionPassword = env.SESSION_PASSWORD?.trim();
  if (!passwordHash || !HASH_FORMAT.test(passwordHash)) return { ok: false };
  if (!sessionPassword || sessionPassword.length < SESSION_PASSWORD_MIN) return { ok: false };
  return { ok: true, passwordHash, sessionPassword };
}
