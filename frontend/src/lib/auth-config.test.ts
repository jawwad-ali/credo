import assert from "node:assert/strict";
import { test } from "node:test";
import { readAuthConfig } from "./auth-config.ts";

const HASH = "scrypt:65536:8:2:c2FsdHNhbHRzYWx0c2FsdA:a2V5a2V5a2V5a2V5a2V5a2V5a2V5a2V5a2V5a2V5a2U";
const SECRET = "x".repeat(40);

test("a hash and a long enough secret make a working setup", () => {
  assert.deepEqual(readAuthConfig({ DASHBOARD_PASSWORD_HASH: HASH, SESSION_PASSWORD: SECRET }), {
    ok: true,
    passwordHash: HASH,
    sessionPassword: SECRET,
  });
});

test("anything missing or wrong means not set up, never open", () => {
  const broken = [
    {},
    { DASHBOARD_PASSWORD_HASH: HASH },
    { SESSION_PASSWORD: SECRET },
    { DASHBOARD_PASSWORD_HASH: "", SESSION_PASSWORD: SECRET },
    { DASHBOARD_PASSWORD_HASH: "my-plain-password", SESSION_PASSWORD: SECRET },
    { DASHBOARD_PASSWORD_HASH: HASH, SESSION_PASSWORD: "x".repeat(31) },
    { DASHBOARD_PASSWORD_HASH: HASH, SESSION_PASSWORD: "   " },
  ];
  for (const env of broken) assert.deepEqual(readAuthConfig(env), { ok: false }, JSON.stringify(env));
});

test("stray spaces around the values are ignored", () => {
  const config = readAuthConfig({ DASHBOARD_PASSWORD_HASH: ` ${HASH} `, SESSION_PASSWORD: ` ${SECRET}\n` });
  assert.equal(config.ok, true);
});
