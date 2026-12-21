import assert from "node:assert/strict";
import { test } from "node:test";
import { safeNext } from "./safe-next.ts";

test("a page of this site is kept, with its query", () => {
  assert.equal(safeNext("/"), "/");
  assert.equal(safeNext("/payments"), "/payments");
  assert.equal(safeNext("/payments?status=failed&page=2"), "/payments?status=failed&page=2");
  assert.equal(
    safeNext("/payments/3fa85f64-5717-4562-b3fc-2c963f66afa6"),
    "/payments/3fa85f64-5717-4562-b3fc-2c963f66afa6",
  );
});

test("the address after # is dropped", () => {
  assert.equal(safeNext("/accounts#top"), "/accounts");
});

test("another site is never the answer", () => {
  const elsewhere = [
    "//evil.com",
    "//evil.com/path",
    "https://evil.com",
    "http://evil.com/payments",
    "javascript:alert(1)",
    "/\\evil.com",
    "\\\\evil.com",
    "/.//evil.com",
    "/payments/%2e%2e//evil.com",
    "/payments/..//evil.com",
    "/\t/evil.com",
    "/\n/evil.com",
    "/ /evil.com",
    "evil.com",
    "payments",
    "",
  ];
  for (const value of elsewhere) assert.equal(safeNext(value), "/", JSON.stringify(value));
});

test("things that are not a string are ignored", () => {
  for (const value of [undefined, null, 42, ["/payments"], { a: 1 }]) assert.equal(safeNext(value), "/");
});

test("the sign-in page is not a place to return to", () => {
  assert.equal(safeNext("/login"), "/");
  assert.equal(safeNext("/login?next=/payments"), "/");
  assert.equal(safeNext("/login/extra"), "/");
});

test("an address that is too long is ignored", () => {
  assert.equal(safeNext(`/${"a".repeat(600)}`), "/");
});
