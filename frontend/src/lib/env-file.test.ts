import assert from "node:assert/strict";
import { test } from "node:test";
import { withEnvValues } from "./env-file.ts";

test("new keys are added at the end and other lines stay as they are", () => {
  const before = "# keys\nCREDO_API_KEY=abc\nSTRIPE_PUBLISHABLE_KEY=pk_test_x\n";
  assert.equal(
    withEnvValues(before, { SESSION_PASSWORD: "s3cret" }),
    `${before}SESSION_PASSWORD=s3cret\n`,
  );
});

test("a key that is already there is replaced where it stands", () => {
  const before = "A=1\nSESSION_PASSWORD=old\nB=2\n";
  assert.equal(withEnvValues(before, { SESSION_PASSWORD: "new" }), "A=1\nSESSION_PASSWORD=new\nB=2\n");
});

test("two copies of a key become one", () => {
  const before = "SESSION_PASSWORD=one\nA=1\nexport SESSION_PASSWORD=two\n";
  assert.equal(withEnvValues(before, { SESSION_PASSWORD: "new" }), "SESSION_PASSWORD=new\nA=1\n");
});

test("a key that only starts with the same letters is not touched", () => {
  const before = "SESSION_PASSWORD_OLD=keep\n";
  assert.equal(
    withEnvValues(before, { SESSION_PASSWORD: "new" }),
    "SESSION_PASSWORD_OLD=keep\nSESSION_PASSWORD=new\n",
  );
});

test("an empty or unterminated file is handled", () => {
  assert.equal(withEnvValues("", { A: "1" }), "A=1\n");
  assert.equal(withEnvValues("B=2", { A: "1" }), "B=2\nA=1\n");
});

test("Windows line breaks are kept", () => {
  assert.equal(withEnvValues("B=2\r\n", { A: "1" }), "B=2\r\nA=1\r\n");
});

test("a value an .env loader would change is refused", () => {
  for (const value of ["a$b", "a b", 'a"b', "a'b", "a\nb", "", "a#b", "${HOME}"]) {
    assert.throws(() => withEnvValues("", { A: value }), /loader would change/, JSON.stringify(value));
  }
  assert.throws(() => withEnvValues("", { "a b": "1" }), /not a name/);
});
