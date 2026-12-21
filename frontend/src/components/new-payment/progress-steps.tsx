"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Problem } from "@/components/problem";
import { stepsOf, type Progress } from "@/lib/progress";

const EVERY_MS = 1000;
const GIVE_UP_AFTER = 45;

const NOT_STARTED: Progress = { status: "created", ledger: false, fee: false };

/** Why the next step may not be arriving. */
function stuck({ status, ledger }: Progress): string {
  if (status !== "succeeded" && !ledger) {
    return "The webhook has not arrived. Check that stripe listen is running and that the API has its STRIPE_WEBHOOK_SECRET.";
  }
  if (!ledger) return "The ledger entry has not appeared. Check the relay and the ledger worker.";
  return "Stripe’s fee is not booked yet. Check the fee-sync worker; the money is already recorded.";
}

export function ProgressSteps({ paymentId }: { paymentId: string }) {
  const [progress, setProgress] = useState(NOT_STARTED);
  const [problem, setProblem] = useState<string | null>(null);
  const [gaveUp, setGaveUp] = useState(false);
  const [signedOut, setSignedOut] = useState(false);

  useEffect(() => {
    let tries = 0;
    let timer: ReturnType<typeof setTimeout>;
    const controller = new AbortController();

    // Each request is scheduled after the last one ends, so they never pile up.
    async function poll() {
      try {
        const response = await fetch(`/api/progress/${paymentId}`, { signal: controller.signal });
        if (response.status === 401) return setSignedOut(true);
        const body = await response.json();
        setProblem(response.ok ? null : body.problem);
        if (response.ok) {
          setProgress(body as Progress);
          if ((body as Progress).fee) return;
        }
      } catch {
        if (controller.signal.aborted) return;
        setProblem("The dashboard server did not answer.");
      }
      if (++tries >= GIVE_UP_AFTER) return setGaveUp(true);
      timer = setTimeout(poll, EVERY_MS);
    }
    poll();

    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [paymentId]);

  const steps = stepsOf(progress);
  const next = steps.findIndex((step) => !step.done);
  return (
    <div className="space-y-4">
      <ol aria-live="polite" className="border-t border-border">
        {steps.map((step, index) => (
          <li key={step.label} className="flex justify-between gap-4 border-b border-border py-3">
            <span className={step.done ? "font-medium" : "text-muted"}>{step.label}</span>
            <span className={`text-sm ${step.done ? "text-success" : "text-waiting"}`}>
              {step.done ? "Done" : index === next && !gaveUp ? "Waiting…" : "Not yet"}
            </span>
          </li>
        ))}
      </ol>
      {problem ? <Problem>{problem}</Problem> : null}
      {gaveUp ? <Problem>{stuck(progress)}</Problem> : null}
      {signedOut ? (
        <Problem>
          Your session has ended.{" "}
          <Link href={`/login?next=${encodeURIComponent(`/payments/${paymentId}`)}`} className="underline">
            Sign in
          </Link>{" "}
          to see the rest.
        </Problem>
      ) : null}
      <Link
        href={`/payments/${paymentId}`}
        className="inline-flex min-h-11 items-center text-primary underline underline-offset-4 hover:decoration-2"
      >
        See where the money went
      </Link>
    </div>
  );
}
