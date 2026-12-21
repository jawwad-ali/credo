"use client";

export default function ErrorPage({ retry }: { error: Error; retry: () => void }) {
  return (
    <div role="alert">
      <h1 className="text-title font-semibold">This screen failed to load</h1>
      <p className="mt-2 text-muted">
        Try again. If it fails twice, check the dashboard&apos;s server log.
      </p>
      <button
        type="button"
        onClick={retry}
        className="mt-4 min-h-11 rounded-lg bg-primary px-4 font-medium text-on-primary hover:opacity-90"
      >
        Try again
      </button>
    </div>
  );
}
