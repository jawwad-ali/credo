"use client";

import { useRouter } from "next/navigation";
import { useRef, useState, useTransition, type FormEvent } from "react";
import { createTestPayment, type Created } from "@/app/(dashboard)/new/actions";
import { Problem } from "@/components/problem";
import { BUTTON, FIELD } from "@/components/form-styles";

export type NewTestPayment = Extract<Created, { ok: true }>;

export function AmountForm({ onCreated }: { onCreated: (payment: NewTestPayment) => void }) {
  const [amount, setAmount] = useState("15.00");
  const [reference, setReference] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const [creating, startTransition] = useTransition();
  const router = useRouter();
  // The same form sent twice keeps its key, so the API makes one payment, not two.
  const sent = useRef({ values: "", key: "" });

  const amountInput = useRef<HTMLInputElement>(null);

  function fail(message: string) {
    setProblem(message);
    amountInput.current?.focus();
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    const values = JSON.stringify([amount, reference]);
    if (sent.current.values !== values) sent.current = { values, key: crypto.randomUUID() };
    const { key } = sent.current;

    setProblem(null);
    startTransition(async () => {
      try {
        const created = await createTestPayment(amount, reference, key);
        if (created.ok) onCreated(created);
        else if (created.signedOut) router.push("/login?next=%2Fnew");
        else fail(created.problem);
      } catch {
        fail("The dashboard server did not answer. Try again.");
      }
    });
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      <label className="block">
        <span className="mb-1 block text-sm text-muted">Amount in US dollars</span>
        <input
          ref={amountInput}
          name="amount"
          inputMode="decimal"
          autoComplete="off"
          required
          value={amount}
          onChange={(event) => setAmount(event.target.value)}
          className={FIELD}
        />
      </label>
      <label className="block">
        <span className="mb-1 block text-sm text-muted">Reference (optional)</span>
        <input
          name="reference"
          autoComplete="off"
          spellCheck={false}
          maxLength={255}
          placeholder="order-1001…"
          value={reference}
          onChange={(event) => setReference(event.target.value)}
          className={FIELD}
        />
      </label>
      {problem ? <Problem>{problem}</Problem> : null}
      <button type="submit" disabled={creating} className={BUTTON}>
        {creating ? "Creating…" : "Create test payment"}
      </button>
    </form>
  );
}
