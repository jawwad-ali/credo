"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Suspense } from "react";
import { SignOutButton } from "./sign-out";

const LINKS = [
  { href: "/", label: "Overview" },
  { href: "/payments", label: "Payments" },
  { href: "/accounts", label: "Accounts" },
  { href: "/new", label: "New test" },
] as const;

function isCurrent(href: string, pathname: string): boolean {
  return href === "/" ? pathname === "/" : pathname.startsWith(href);
}

function NavList({ pathname }: { pathname: string | null }) {
  return (
    <ul className="flex md:flex-col md:gap-1">
      {LINKS.map(({ href, label }) => (
        <li key={href} className="flex-1">
          <Link
            href={href}
            aria-current={pathname !== null && isCurrent(href, pathname) ? "page" : undefined}
            className="flex min-h-12 items-center justify-center rounded-lg text-xs text-muted transition-colors duration-150 hover:text-text aria-[current=page]:font-semibold aria-[current=page]:text-primary md:min-h-11 md:justify-start md:px-3 md:text-sm"
          >
            {label}
          </Link>
        </li>
      ))}
      <li className="flex-1 md:mt-6 md:flex-none md:border-t md:border-border md:pt-3">
        <SignOutButton />
      </li>
    </ul>
  );
}

function CurrentNavList() {
  return <NavList pathname={usePathname()} />;
}

/** A bar at the bottom on phones, a column at the side from tablet width up. */
export function Nav() {
  return (
    <nav
      aria-label="Main"
      className="fixed inset-x-0 bottom-0 z-10 border-t border-border bg-surface pb-[env(safe-area-inset-bottom)] md:static md:w-52 md:shrink-0 md:border-t-0 md:border-r md:p-4"
    >
      <p translate="no" className="hidden px-3 pb-5 text-xl font-semibold md:block">
        Credo
      </p>
      {/* The path is only known per request on dynamic routes, so it streams in. */}
      <Suspense fallback={<NavList pathname={null} />}>
        <CurrentNavList />
      </Suspense>
    </nav>
  );
}
