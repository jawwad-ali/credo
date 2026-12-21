// npm run set-password: choose the dashboard password.
//
// It asks for the password without showing it, then writes two lines to .env.local:
// DASHBOARD_PASSWORD_HASH (the password is never stored, only this hash) and
// SESSION_PASSWORD (a fresh random secret, so changing the password signs everyone out).
// Nothing secret is printed. Another file can be chosen with --file <path>.
import { randomBytes } from "node:crypto";
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { withEnvValues } from "../src/lib/env-file.ts";
import { hashPassword } from "../src/lib/password.ts";
import { askHidden } from "./hidden-prompt.ts";

const MIN_LENGTH = 16;

const flag = process.argv.indexOf("--file");
const target =
  flag > 0 && process.argv[flag + 1]
    ? process.argv[flag + 1]
    : fileURLToPath(new URL("../.env.local", import.meta.url));

async function readPipedLines(): Promise<string[]> {
  let text = "";
  for await (const chunk of process.stdin) text += chunk;
  return text.split(/\r?\n/);
}

// Input that comes from a pipe cannot be hidden; it is for automated runs.
const piped = process.stdin.isTTY ? null : await readPipedLines();

function ask(question: string): Promise<string> {
  if (!piped) return askHidden(question, process.stdin, process.stdout);
  process.stdout.write(`${question}\n`);
  return Promise.resolve(piped.shift() ?? "");
}

try {
  const password = await ask(`New dashboard password, ${MIN_LENGTH} characters or more (nothing is shown): `);
  if ([...password].length < MIN_LENGTH) {
    throw new Error(`That is shorter than ${MIN_LENGTH} characters. A phrase of several words is easy to remember and hard to guess. Nothing was saved.`);
  }
  if ((await ask("Type it again: ")) !== password) {
    throw new Error("The two did not match. Nothing was saved.");
  }

  const values = {
    DASHBOARD_PASSWORD_HASH: await hashPassword(password),
    SESSION_PASSWORD: randomBytes(48).toString("base64url"),
  };
  const before = existsSync(target) ? readFileSync(target, "utf8") : "";
  writeFileSync(target, withEnvValues(before, values));
  console.log(`Saved to ${target}.`);
  console.log("Restart the dashboard to use it. Anyone who is signed in is signed out.");
} catch (error) {
  console.error(error instanceof Error ? error.message : error);
  process.exitCode = 1;
}
