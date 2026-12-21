"use client";

import { Elements, PaymentElement, useElements, useStripe } from "@stripe/react-stripe-js";
import type { Stripe } from "@stripe/stripe-js";
import { useState, type FormEvent } from "react";
import { Problem } from "@/components/problem";
import { formatMoney } from "@/lib/money";
import { BUTTON } from "@/components/form-styles";
import { useAppearance } from "./use-appearance";

type CardFormProps = { amountMinor: number; onPaid: () => void };

function CardForm({ amountMinor, onPaid }: CardFormProps) {
  const stripe = useStripe();
  const elements = useElements();
  const [problem, setProblem] = useState<string | null>(null);
  const [paying, setPaying] = useState(false);
  const [processing, setProcessing] = useState(false);

  async function pay(event: FormEvent) {
    event.preventDefault();
    if (!stripe || !elements) return;
    setPaying(true);
    setProblem(null);
    // The card goes from Stripe's iframe straight to Stripe, never through our servers.
    const { error, paymentIntent } = await stripe.confirmPayment({
      elements,
      redirect: "if_required",
    });
    if (paymentIntent?.status === "succeeded") return onPaid();

    setPaying(false);
    if (paymentIntent?.status === "processing") return setProcessing(true);
    setProblem(error?.message ?? "Stripe needs another step for this method. Try a card.");
  }

  return (
    <form onSubmit={pay} className="space-y-4">
      <PaymentElement
        options={{
          layout: { type: "accordion", defaultCollapsed: false },
          paymentMethodOrder: ["card"],
          wallets: { link: "never" }, // its sign-up fields push the Pay button off a phone
        }}
        onLoadError={({ error }) => setProblem(error.message ?? "The card form did not load.")}
      />
      {problem ? <Problem>{problem}</Problem> : null}
      {processing ? (
        <p role="status" className="text-waiting">
          Stripe is still processing this payment; bank payments take days. It shows as succeeded in
          Payments once Stripe confirms it.
        </p>
      ) : (
        <button type="submit" disabled={!stripe || paying} className={BUTTON}>
          {paying ? "Paying…" : `Pay ${formatMoney(amountMinor, "USD")}`}
        </button>
      )}
    </form>
  );
}

type CardStepProps = CardFormProps & { stripe: Promise<Stripe | null>; clientSecret: string };

export function CardStep({ stripe, clientSecret, ...form }: CardStepProps) {
  const appearance = useAppearance();
  const fonts = [
    { cssSrc: "https://fonts.googleapis.com/css2?family=Poppins:wght@400;500;600&display=swap" },
  ];
  return (
    <Elements stripe={stripe} options={{ clientSecret, appearance, fonts }}>
      <CardForm {...form} />
    </Elements>
  );
}
