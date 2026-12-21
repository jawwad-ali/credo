const KEY = /^[A-Z_][A-Z0-9_]*$/;
// Characters an .env loader leaves alone. "$" is left out on purpose: it is expanded.
const PLAIN_VALUE = /^[A-Za-z0-9_:.+/=-]+$/;

/**
 * The text of an .env file with these keys set, nothing else touched: other lines and
 * comments stay, a key that is already there is replaced in place, a new key goes last.
 */
export function withEnvValues(text: string, values: Record<string, string>): string {
  const eol = text.includes("\r\n") ? "\r\n" : "\n";
  const lines = text === "" ? [] : text.split(/\r?\n/);
  if (lines.length > 0 && lines[lines.length - 1] === "") lines.pop(); // the final line break

  for (const [key, value] of Object.entries(values)) {
    if (!KEY.test(key)) throw new Error(`${key} is not a name an .env file can hold`);
    if (!PLAIN_VALUE.test(value)) {
      throw new Error(`${key} holds characters that an .env loader would change`);
    }
    const assignment = new RegExp(`^\\s*(?:export\\s+)?${key}\\s*=`);
    const first = lines.findIndex((line) => assignment.test(line));
    if (first === -1) {
      lines.push(`${key}=${value}`);
      continue;
    }
    lines[first] = `${key}=${value}`;
    for (let i = lines.length - 1; i > first; i--) {
      if (assignment.test(lines[i])) lines.splice(i, 1); // a second copy would be ambiguous
    }
  }
  return lines.join(eol) + eol;
}
