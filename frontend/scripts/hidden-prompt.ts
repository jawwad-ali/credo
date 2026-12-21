import { StringDecoder } from "node:string_decoder";

type Chunk = Buffer | string;

/** The parts of a terminal's input stream this needs, so a test can stand in for one. */
export type Input = {
  setRawMode?: (mode: boolean) => unknown;
  resume: () => unknown;
  pause: () => unknown;
  on: (event: "data", listener: (chunk: Chunk) => void) => unknown;
  off: (event: "data", listener: (chunk: Chunk) => void) => unknown;
};
export type Output = { write: (text: string) => unknown };

// Arrow, Home, End, Delete and similar keys arrive as escape sequences, not as text.
const KEY_SEQUENCES = /\u001b(?:\[[0-9;]*[A-Za-z~]|O[A-Za-z])/g;

/** Asks one question on a terminal and reads the answer without showing a single character. */
export function askHidden(question: string, input: Input, output: Output): Promise<string> {
  output.write(question);
  return new Promise((resolve, reject) => {
    const decoder = new StringDecoder("utf8"); // a pasted character can arrive in two pieces
    let typed: string[] = [];

    function finish() {
      input.setRawMode?.(false);
      input.pause();
      input.off("data", onData);
    }

    function onData(chunk: Chunk) {
      const text = (typeof chunk === "string" ? chunk : decoder.write(chunk)).replace(KEY_SEQUENCES, "");
      for (const character of text) {
        if (character === "\u0003") {
          finish();
          reject(new Error("Cancelled. Nothing was saved."));
          return;
        }
        if (character === "\r" || character === "\n") {
          finish();
          output.write("\n");
          resolve(typed.join(""));
          return;
        }
        if (character === "\u007f" || character === "\b") typed = typed.slice(0, -1);
        else if (character >= " ") typed.push(character); // other control keys are ignored
      }
    }

    input.setRawMode?.(true);
    input.resume();
    input.on("data", onData);
  });
}
