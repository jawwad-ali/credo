import assert from "node:assert/strict";
import { test } from "node:test";
import { sealData } from "iron-session";
import { COOKIE_OPTIONS, SESSION_COOKIE, SESSION_SECONDS, isSignedIn, newSession } from "./session-core.ts";

const SECRET = "a-long-secret-for-tests-only-0123456789abcdef";
const HOUR = 3_600_000;

test("a new session is accepted", async () => {
  assert.equal(await isSignedIn(await newSession(SECRET), SECRET), true);
});

test("no cookie, an empty one, or rubbish is not a session", async () => {
  for (const value of [undefined, "", "not-a-seal", "Fe26.2**x*y*z", "a".repeat(500)]) {
    assert.equal(await isSignedIn(value, SECRET), false, String(value));
  }
});

test("a session made with another secret is refused", async () => {
  const seal = await newSession(SECRET);
  assert.equal(await isSignedIn(seal, "another-long-secret-for-tests-0123456789abcdef"), false);
});

test("an edited cookie is refused wherever it was edited", async () => {
  const seal = await newSession(SECRET);
  for (const at of [5, Math.floor(seal.length / 2), seal.length - 3]) {
    const flipped = seal.slice(0, at) + (seal[at] === "A" ? "B" : "A") + seal.slice(at + 1);
    assert.equal(await isSignedIn(flipped, SECRET), false, `edited at ${at}`);
  }
});

test("a session ends after eight hours", async () => {
  const signedInAt = Date.now() - SESSION_SECONDS * 1000 + 5_000;
  const seal = await newSession(SECRET, signedInAt);
  assert.equal(await isSignedIn(seal, SECRET, signedInAt + HOUR), true);
  assert.equal(await isSignedIn(seal, SECRET, signedInAt + 8 * HOUR + 1), false);
  assert.equal(await isSignedIn(seal, SECRET, signedInAt + 30 * HOUR), false);
});

test("a session claiming to be from the future is refused", async () => {
  const seal = await newSession(SECRET, Date.now() + 10 * HOUR);
  assert.equal(await isSignedIn(seal, SECRET), false);
});

test("a sealed value without a sign-in time is not a session", async () => {
  const asText = String(Date.now()); // a number written as text must not count either
  for (const data of [{}, { signedInAt: "now" }, { signedInAt: asText }, { signedInAt: null }, { user: "admin" }]) {
    const seal = await sealData(data, { password: SECRET, ttl: SESSION_SECONDS });
    assert.equal(await isSignedIn(seal, SECRET), false, JSON.stringify(data));
  }
});

test("the cookie cannot be read by scripts, is HTTPS-only and stays on this site", () => {
  assert.deepEqual(COOKIE_OPTIONS, { httpOnly: true, secure: true, sameSite: "lax", path: "/" });
  assert.ok(SESSION_COOKIE.startsWith("__Host-"));
});
