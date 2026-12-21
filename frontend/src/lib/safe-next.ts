/**
 * Where to go after signing in. Only a path on this site is accepted: anything else
 * ("//evil.com", "https://evil.com", "/\evil.com") would turn the sign-in page into a
 * link that sends people to someone else's site.
 */
export function safeNext(value: unknown): string {
  if (typeof value !== "string" || value.length > 512) return "/";
  if (!value.startsWith("/") || value.startsWith("//")) return "/";
  for (const character of value) {
    const code = character.codePointAt(0) ?? 0;
    // Browsers drop tabs and newlines inside a URL, so "/\t/evil.com" would become "//evil.com".
    if (code <= 0x20 || code === 0x7f || character === "\\") return "/";
  }

  let url: URL;
  try {
    url = new URL(value, "http://credo.invalid");
  } catch {
    return "/";
  }
  if (url.origin !== "http://credo.invalid") return "/";
  if (url.pathname === "/login" || url.pathname.startsWith("/login/")) return "/";

  // Dot segments are resolved by now: "/.//evil.com" has become "//evil.com".
  const path = url.pathname + url.search;
  return path.startsWith("//") ? "/" : path;
}
