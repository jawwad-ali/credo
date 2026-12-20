export function Problem({ children }: { children: React.ReactNode }) {
  return (
    <p role="alert" className="max-w-prose text-danger">
      {children}
    </p>
  );
}
