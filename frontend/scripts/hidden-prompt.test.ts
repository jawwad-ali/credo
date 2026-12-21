import assert from "node:assert/strict";
import { EventEmitter } from "node:events";
import { test } from "node:test";
import { askHidden } from "./hidden-prompt.ts";

/** A terminal stand-in that records what is shown and which mode it was left in. */
function terminal() {
  const events = new EventEmitter();
  const shown: string[] = [];
  const modes: boolean[] = [];
  let paused = false;
  return {
    shown,
    modes,
    isPaused: () => paused,
    listeners: () => events.listenerCount("data"),
    type: (chunk: Buffer | string) => events.emit("data", chunk),
    input: {
      setRawMode: (mode: boolean) => modes.push(mode),
      resume: () => (paused = false),
      pause: () => (paused = true),
      on: (_event: "data", listener: (chunk: Buffer | string) => void) => events.on("data", listener),
      off: (_event: "data", listener: (chunk: Buffer | string) => void) => events.off("data", listener),
    },
    output: { write: (text: string) => shown.push(text) },
  };
}

test("what is typed comes back and none of it is ever shown", async () => {
  const term = terminal();
  const answer = askHidden("Password: ", term.input, term.output);
  for (const key of "pass word") term.type(key);
  term.type("\r");
  assert.equal(await answer, "pass word");
  assert.deepEqual(term.shown, ["Password: ", "\n"]);
});

test("raw mode is on while asking and off afterwards, with nothing left listening", async () => {
  const term = terminal();
  const answer = askHidden("? ", term.input, term.output);
  assert.deepEqual(term.modes, [true]);
  assert.equal(term.listeners(), 1);
  term.type("x\n");
  await answer;
  assert.deepEqual(term.modes, [true, false]);
  assert.equal(term.listeners(), 0);
  assert.equal(term.isPaused(), true);
});

test("backspace removes the last character, in both forms, even a wide one", async () => {
  const term = terminal();
  const answer = askHidden("? ", term.input, term.output);
  term.type("abcd");
  term.type("\u007f"); // Windows Terminal and most others
  term.type("\b"); // some consoles
  term.type("\u{1F600}x"); // an emoji is one character, not two halves
  term.type("\u007f");
  term.type("\u007f");
  term.type("e\r");
  assert.equal(await answer, "abe");
});

test("a pasted password arrives in one piece", async () => {
  const term = terminal();
  const answer = askHidden("? ", term.input, term.output);
  term.type("correct horse battery staple\r");
  assert.equal(await answer, "correct horse battery staple");
});

test("arrow and similar keys are not typed into the password", async () => {
  const term = terminal();
  const answer = askHidden("? ", term.input, term.output);
  term.type("ab");
  term.type("\u001b[D"); // left
  term.type("\u001b[1;5C"); // ctrl+right
  term.type("\u001b[3~"); // delete
  term.type("\u001bOH"); // home
  term.type("c\r");
  assert.equal(await answer, "abc");
});

test("a character split across two pieces is put back together", async () => {
  const term = terminal();
  const answer = askHidden("? ", term.input, term.output);
  const bytes = Buffer.from("caf\u00e9", "utf8");
  term.type(bytes.subarray(0, 4)); // "caf" and the first byte of "é"
  term.type(bytes.subarray(4));
  term.type(Buffer.from("\r"));
  assert.equal(await answer, "caf\u00e9");
});

test("Ctrl+C cancels, restores the terminal and keeps what was typed to itself", async () => {
  const term = terminal();
  const answer = askHidden("? ", term.input, term.output);
  term.type("secret");
  term.type("\u0003");
  await assert.rejects(answer, /Cancelled/);
  assert.deepEqual(term.modes, [true, false]);
  assert.equal(term.listeners(), 0);
  assert.ok(!term.shown.join("").includes("secret"));
});

test("an empty answer is an empty string", async () => {
  const term = terminal();
  const answer = askHidden("? ", term.input, term.output);
  term.type("\r");
  assert.equal(await answer, "");
});
