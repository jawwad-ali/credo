import assert from "node:assert/strict";
import { test } from "node:test";
import { apiPath, pageHref, parseQuery } from "./payments-query.ts";

test("only a known status and a single cursor are taken from the URL", () => {
  assert.deepEqual(parseQuery({ status: "failed", cursor: "abc=" }), {
    status: "failed",
    cursor: "abc=",
  });
  for (const bad of ["nope", "toString", "", ["failed", "created"]]) {
    assert.equal(parseQuery({ status: bad }).status, undefined, String(bad));
  }
  assert.equal(parseQuery({ cursor: ["a", "b"] }).cursor, undefined);
  assert.equal(parseQuery({ cursor: "" }).cursor, undefined);
});

test("page links keep the filter and escape the cursor", () => {
  assert.equal(pageHref({}), "/payments");
  assert.equal(pageHref({ status: "failed" }), "/payments?status=failed");
  assert.equal(
    pageHref({ status: "failed", cursor: "a&b=" }),
    "/payments?status=failed&cursor=a%26b%3D",
  );
});

test("the API is asked for one page", () => {
  assert.equal(apiPath({}), "/payments?limit=20");
  assert.equal(
    apiPath({ status: "created", cursor: "xy" }),
    "/payments?status=created&cursor=xy&limit=20",
  );
});
