"use client";

import { loadStripe } from "@stripe/stripe-js/pure";
import { useState } from "react";
import { Problem } from "@/components/problem";
import { formatMoney } from "@/lib/money";
import { AmountForm, type NewTestPayment } from "./amount-form";
import { CardStep } from "./card-step";
import { ProgressSteps } from "./progress-steps";

type Stripe = ReturnType<typeof loadStripe>;

// One load per browser tab, started only when a card form is about to be shown.
let stripePromise: Stripe | undefined;

export function NewPayment({ publishableKey }: { publishableKey: string }) {
  const [payment, setPayment] = useState<(NewTestPayment & { stripe: Stripe }) | null>(null);
  const [paid, setPaid] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  function showCardForm(created: NewTestPayment) {
    stripePromise ??= loadStripe(publishableKey, {
      developerTools: { assistant: { enabled: false } }, // its badge covers the phone's nav bar
    }).catch(() => {
      stripePromise = undefined; // try again with the next payment
      setProblem("Stripe’s card form could not load. Check the connection, then start again.");
      return null;
    });
    setProblem(null);
    setPayment({ ...created, stripe: stripePromise });
  }

  if (!payment) return <AmountForm onCreated={showCardForm} />;

  return (
    <div className="space-y-5">
      {problem ? <Problem>{problem}</Problem> : null}
      <p className="text-figure font-semibold">{formatMoney(payment.amountMinor, "USD")}</p>
      {paid ? (
        <ProgressSteps paymentId={payment.paymentId} />
      ) : (
        <>
          <p className="text-sm text-muted">
            Test cards: <span translate="no">4242 4242 4242 4242</span> succeeds,{" "}
            <span translate="no">4000 0000 0000 0002</span> is declined. Any future date and any
            CVC.
          </p>
          <CardStep
            stripe={payment.stripe}
            clientSecret={payment.clientSecret}
            amountMinor={payment.amountMinor}
            onPaid={() => setPaid(true)}
          />
        </>
      )}
      <button
        type="button"
        onClick={() => {
          setPayment(null);
          setPaid(false);
        }}
        className="block min-h-11 text-sm text-muted underline underline-offset-4 hover:text-text"
      >
        Start another payment
      </button>
    </div>
  );
}
