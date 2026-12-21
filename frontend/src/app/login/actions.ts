"use server";

import { redirect } from "next/navigation";
import { NOT_SET_UP, readAuthConfig } from "@/lib/auth-config";
import { createLockout, type Lockout } from "@/lib/lockout";
import { verifyPassword } from "@/lib/password";
import { safeNext } from "@/lib/safe-next";
import { endSession, startSession } from "@/lib/session";

export type SignInState = { error: string | null };

const MAX_PASSWORD_LENGTH = 1024;

// One count for the whole server, kept on globalThis so every bundle shares it.
const LOCKOUT = Symbol.for("credo.login.lockout");
function lockout(): Lockout {
  const store = globalThis as unknown as Record<symbol, Lockout | undefined>;
  return (store[LOCKOUT] ??= createLockout());
}

function wait(ms: number): string {
  const minutes = Math.ceil(ms / 60_000);
  return `${minutes} ${minutes === 1 ? "minute" : "minutes"}`;
}

const tooMany = (ms: number) => `Too many wrong passwords. Try again in ${wait(ms)}.`;

// A Server Action is a public endpoint: anyone can POST to it, so nothing here is taken on trust.
export async function signIn(_previous: SignInState, formData: FormData): Promise<SignInState> {
  const config = readAuthConfig(process.env);
  if (!config.ok) return { error: NOT_SET_UP };

  const password = formData.get("password");
  if (typeof password !== "string" || password === "") return { error: "Enter the password." };

  // Counted before it is checked, so a flood of tries cannot all be checked.
  const attempt = lockout().begin();
  if (!attempt.allowed) return { error: tooMany(attempt.retryAfterMs) };

  const right =
    password.length <= MAX_PASSWORD_LENGTH && (await verifyPassword(password, config.passwordHash));
  if (!right) {
    const locked = lockout().lockedFor();
    if (locked > 0) return { error: tooMany(locked) };
    const left = lockout().triesLeft();
    return { error: `Wrong password. ${left} ${left === 1 ? "try" : "tries"} left.` };
  }

  lockout().succeed();
  await startSession(config.sessionPassword);
  redirect(safeNext(formData.get("next")));
}

export async function signOut(): Promise<void> {
  await endSession();
  redirect("/login");
}
