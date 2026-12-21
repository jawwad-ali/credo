export type Attempt = { allowed: true } | { allowed: false; retryAfterMs: number };

type Options = { maxTries?: number; lockMs?: number; now?: () => number };

/**
 * Counts wrong passwords for the one account. A try is counted before it is checked, so
 * many tries sent at once cannot all be checked: the last allowed try locks the rest out.
 * A right password resets the count; old wrong tries are forgotten after the lock time.
 */
export function createLockout({ maxTries = 5, lockMs = 15 * 60_000, now = Date.now }: Options = {}) {
  let tries = 0;
  let windowStart = 0;
  let lockedUntil = 0;

  function lockedFor(): number {
    return Math.max(0, lockedUntil - now());
  }

  return {
    /** Ask before checking a password. */
    begin(): Attempt {
      const time = now();
      if (time < lockedUntil) return { allowed: false, retryAfterMs: lockedUntil - time };
      if (lockedUntil !== 0 || (tries > 0 && time - windowStart >= lockMs)) {
        tries = 0;
        lockedUntil = 0;
      }
      if (tries === 0) windowStart = time;
      tries += 1;
      if (tries >= maxTries) lockedUntil = time + lockMs;
      return { allowed: true };
    },
    /** The password was right. */
    succeed(): void {
      tries = 0;
      lockedUntil = 0;
    },
    lockedFor,
    triesLeft(): number {
      return Math.max(0, maxTries - tries);
    },
  };
}

export type Lockout = ReturnType<typeof createLockout>;
