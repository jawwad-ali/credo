import assert from "node:assert/strict";
import { test } from "node:test";
import { createLockout } from "./lockout.ts";

const MINUTE = 60_000;

function clock() {
  let time = 1_000_000;
  return { now: () => time, advance: (ms: number) => (time += ms) };
}

test("five tries are allowed and the fifth wrong one locks", () => {
  const lockout = createLockout({ now: clock().now });
  for (let i = 1; i <= 5; i++) assert.deepEqual(lockout.begin(), { allowed: true });
  assert.ok(lockout.lockedFor() > 0);
  assert.equal(lockout.triesLeft(), 0);
  const sixth = lockout.begin();
  assert.equal(sixth.allowed, false);
});

test("the count of tries left goes down by one each time", () => {
  const lockout = createLockout({ now: clock().now });
  lockout.begin();
  assert.equal(lockout.triesLeft(), 4);
  lockout.begin();
  assert.equal(lockout.triesLeft(), 3);
  assert.equal(lockout.lockedFor(), 0);
});

test("the right password on the fifth try gets in and clears the count", () => {
  const lockout = createLockout({ now: clock().now });
  for (let i = 0; i < 5; i++) lockout.begin();
  lockout.succeed();
  assert.equal(lockout.lockedFor(), 0);
  assert.deepEqual(lockout.begin(), { allowed: true });
  assert.equal(lockout.triesLeft(), 4);
});

test("the lock says how long is left and ends after fifteen minutes", () => {
  const time = clock();
  const lockout = createLockout({ now: time.now });
  for (let i = 0; i < 5; i++) lockout.begin();
  time.advance(10 * MINUTE);
  assert.deepEqual(lockout.begin(), { allowed: false, retryAfterMs: 5 * MINUTE });
  time.advance(5 * MINUTE);
  assert.deepEqual(lockout.begin(), { allowed: true });
  assert.equal(lockout.triesLeft(), 4); // a fresh start, not one try from the lock
});

test("a lock that ended does not leave the count behind", () => {
  const time = clock();
  const lockout = createLockout({ now: time.now });
  for (let i = 0; i < 5; i++) lockout.begin();
  time.advance(16 * MINUTE);
  for (let i = 0; i < 4; i++) assert.deepEqual(lockout.begin(), { allowed: true });
  assert.equal(lockout.lockedFor(), 0);
});

test("wrong tries spread far apart never add up to a lock", () => {
  const time = clock();
  const lockout = createLockout({ now: time.now });
  for (let day = 0; day < 20; day++) {
    assert.deepEqual(lockout.begin(), { allowed: true });
    // Each one is the first of a new count, so it is never one step from the lock.
    assert.equal(lockout.lockedFor(), 0);
    assert.equal(lockout.triesLeft(), 4);
    time.advance(16 * MINUTE);
  }
});

test("tries sent at once cannot all be checked", () => {
  const lockout = createLockout({ now: clock().now });
  const results = Array.from({ length: 50 }, () => lockout.begin());
  assert.equal(results.filter((attempt) => attempt.allowed).length, 5);
});
