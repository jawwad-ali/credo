"use client";

import { useActionState, useEffect, useRef } from "react";
import { signIn, type SignInState } from "@/app/login/actions";
import { BUTTON, FIELD } from "@/components/form-styles";
import { Problem } from "@/components/problem";

const START: SignInState = { error: null };

export function LoginForm({ next }: { next: string }) {
  const [state, submit, pending] = useActionState(signIn, START);
  const password = useRef<HTMLInputElement>(null);

  // After a wrong password the cursor is already where the next try goes.
  useEffect(() => {
    if (state.error) password.current?.focus();
  }, [state]);

  return (
    <form action={submit} className="space-y-4">
      <input type="hidden" name="next" value={next} />
      <label className="block">
        <span className="mb-1 block text-sm text-muted">Password</span>
        <input
          ref={password}
          type="password"
          name="password"
          autoComplete="current-password"
          required
          maxLength={1024}
          className={FIELD}
        />
      </label>
      {state.error ? <Problem>{state.error}</Problem> : null}
      <button type="submit" disabled={pending} className={BUTTON}>
        {pending ? "Signing in…" : "Sign in"}
      </button>
    </form>
  );
}
