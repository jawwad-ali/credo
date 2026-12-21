import { NextResponse, type NextRequest } from "next/server";
import { readAuthConfig } from "@/lib/auth-config";
import { safeNext } from "@/lib/safe-next";
import { SESSION_COOKIE, isSignedIn } from "@/lib/session-core";

/** Next insists on an absolute URL here: it is made from the address the browser used. */
function redirectTo(request: NextRequest, location: string) {
  return NextResponse.redirect(new URL(location, request.url));
}

/**
 * The front door: no session, no page. This is a quick check of the cookie only. Data is
 * protected again where it is read (lib/api.ts) and each action checks for itself,
 * because a request can reach those without passing through here.
 */
export async function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl;
  const config = readAuthConfig(process.env);
  const signedIn =
    config.ok &&
    (await isSignedIn(request.cookies.get(SESSION_COOKIE)?.value, config.sessionPassword));

  if (pathname === "/login") {
    // Someone who is already in has no use for the form.
    if (signedIn && request.method === "GET") {
      return redirectTo(request, safeNext(request.nextUrl.searchParams.get("next")));
    }
    return NextResponse.next();
  }
  if (signedIn) return NextResponse.next();

  if (pathname.startsWith("/api/")) {
    return NextResponse.json({ problem: "Sign in required." }, { status: 401 });
  }
  if (request.method === "GET" || request.method === "HEAD") {
    return redirectTo(request, `/login?next=${encodeURIComponent(pathname + search)}`);
  }
  // A Server Action is a POST to a page. It checks the session itself and answers with
  // a message the page can show, which a redirect to the sign-in page could not do.
  if (request.headers.has("next-action")) return NextResponse.next();
  return new NextResponse(null, { status: 401 });
}

export const config = {
  // Everything except Next's own assets and the icon.
  matcher: ["/((?!_next/|icon\\.svg$|favicon\\.ico$).*)"],
};
