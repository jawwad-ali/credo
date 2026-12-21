import type { Metadata } from "next";
import { connection } from "next/server";
import { Suspense } from "react";
import { LoginForm } from "@/components/login-form";
import { Problem } from "@/components/problem";
import { NOT_SET_UP, readAuthConfig } from "@/lib/auth-config";
import { safeNext } from "@/lib/safe-next";

export const metadata: Metadata = { title: "Sign in" };

async function Panel({ searchParams }: { searchParams: PageProps<"/login">["searchParams"] }) {
  await connection(); // the settings are read when the page is asked for, not when it is built
  if (!readAuthConfig(process.env).ok) return <Problem>{NOT_SET_UP}</Problem>;
  const { next } = await searchParams;
  return <LoginForm next={safeNext(next)} />;
}

export default function LoginPage({ searchParams }: PageProps<"/login">) {
  return (
    <main id="main" className="mx-auto flex min-h-dvh w-full max-w-sm flex-col justify-center px-4 py-10">
      <p translate="no" className="mb-2 text-xl font-semibold">
        Credo
      </p>
      <h1 className="mb-6 text-title font-semibold">Sign in</h1>
      <Suspense fallback={<p className="text-muted">Loading…</p>}>
        <Panel searchParams={searchParams} />
      </Suspense>
    </main>
  );
}
