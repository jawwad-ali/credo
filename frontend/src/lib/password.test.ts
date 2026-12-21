import assert from "node:assert/strict";
import { test } from "node:test";
import { HASH_FORMAT, SCRYPT_COST, hashPassword, verifyPassword } from "./password.ts";

const FAST = { n: 1024, r: 8, p: 1 };
const PASSWORD = "correct horse battery staple";

test("a hash accepts the password it came from and no other", async () => {
  const hash = await hashPassword(PASSWORD, FAST);
  assert.match(hash, HASH_FORMAT);
  assert.equal(await verifyPassword(PASSWORD, hash), true);
  assert.equal(await verifyPassword(PASSWORD.slice(0, -1), hash), false);
  assert.equal(await verifyPassword(`${PASSWORD} `, hash), false);
  assert.equal(await verifyPassword("", hash), false);
});

test("the password is not in the hash, and each hash has its own salt", async () => {
  const [first, second] = await Promise.all([hashPassword(PASSWORD, FAST), hashPassword(PASSWORD, FAST)]);
  assert.notEqual(first, second);
  assert.ok(!first.includes(PASSWORD));
  assert.equal(await verifyPassword(PASSWORD, first), true);
  assert.equal(await verifyPassword(PASSWORD, second), true);
});

test("the real cost is the default and is written into the hash", async () => {
  const hash = await hashPassword(PASSWORD);
  assert.ok(hash.startsWith(`scrypt:${SCRYPT_COST.n}:${SCRYPT_COST.r}:${SCRYPT_COST.p}:`));
  assert.equal(await verifyPassword(PASSWORD, hash), true);
  assert.equal(await verifyPassword("another password", hash), false);
});

test("the same word typed in another Unicode form still matches", async () => {
  const hash = await hashPassword("caf\u00e9 au lait 2026", FAST);
  assert.equal(await verifyPassword("cafe\u0301 au lait 2026", hash), true);
});

test("anything that is not a good hash is refused instead of throwing", async () => {
  const good = await hashPassword(PASSWORD, FAST);
  const parts = good.split(":");
  const flipped = [...parts];
  flipped[5] = (parts[5][0] === "A" ? "B" : "A") + parts[5].slice(1);
  const bad = [
    "",
    "plain text",
    PASSWORD,
    "scrypt:1024:8:1:aa:bb",
    flipped.join(":"),
    ["scrypt", 1000, 8, 1, parts[4], parts[5]].join(":"), // not a power of two
    ["scrypt", 1 << 20, 16, 1, parts[4], parts[5]].join(":"), // would need 2 GiB
    ["scrypt", 1024, 8, 0, parts[4], parts[5]].join(":"),
  ];
  for (const stored of bad) {
    assert.equal(await verifyPassword(PASSWORD, stored), false, stored);
  }
});
