"use client";

import type { Appearance } from "@stripe/stripe-js";
import { useSyncExternalStore } from "react";

const DARK = "(prefers-color-scheme: dark)";

function subscribe(onChange: () => void) {
  const query = window.matchMedia(DARK);
  query.addEventListener("change", onChange);
  return () => query.removeEventListener("change", onChange);
}

/** Stripe's form is in its own iframe, so it is handed the values of our colour tokens. */
export function useAppearance(): Appearance {
  const dark = useSyncExternalStore(
    subscribe,
    () => window.matchMedia(DARK).matches,
    () => false,
  );
  const styles = getComputedStyle(document.documentElement);
  const token = (name: string) => styles.getPropertyValue(`--${name}`).trim();
  return {
    theme: dark ? "night" : "stripe",
    variables: {
      colorPrimary: token("primary"),
      colorBackground: token("surface"),
      colorText: token("text"),
      colorTextSecondary: token("muted"),
      colorDanger: token("danger"),
      fontFamily: "Poppins, sans-serif",
      borderRadius: "8px",
    },
  };
}
