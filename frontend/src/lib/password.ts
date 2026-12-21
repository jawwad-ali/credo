import { randomBytes, scrypt, timingSafeEqual } from "node:crypto";

export type ScryptCost = { n: number; r: number; p: number };

/** OWASP's second scrypt setting: 64 MiB of memory, two lanes. About 0.2 s a guess. */
export const SCRYPT_COST: ScryptCost = { n: 65536, r: 8, p: 2 };

/** A stored hash is scrypt:<n>:<r>:<p>:<salt>:<key>. It has no "$", which .env loaders expand. */
export const HASH_FORMAT = /^scrypt:\d+:\d+:\d+:[A-Za-z0-9_-]+:[A-Za-z0-9_-]+$/;

const KEY_BYTES = 32;
const SALT_BYTES = 16;
const MAX_MEMORY = 256 * 1024 * 1024;

function derive(
  password: string,
  salt: Buffer,
  keyBytes: number,
  { n, r, p }: ScryptCost,
): Promise<Buffer> {
  return new Promise((resolve, reject) => {
    // NFKC: the same password typed on another keyboard or device still matches.
    const input = password.normalize("NFKC");
    scrypt(input, salt, keyBytes, { N: n, r, p, maxmem: MAX_MEMORY }, (error, key) => {
      if (error) reject(error);
      else resolve(key);
    });
  });
}

/** A cost this code is willing to run: a power of two that fits in the memory limit. */
function isAcceptable({ n, r, p }: ScryptCost): boolean {
  return (
    Number.isInteger(n) &&
    n >= 1024 &&
    n <= 1 << 20 &&
    (n & (n - 1)) === 0 &&
    r >= 1 &&
    r <= 16 &&
    p >= 1 &&
    p <= 8 &&
    128 * n * r <= MAX_MEMORY
  );
}

export async function hashPassword(password: string, cost: ScryptCost = SCRYPT_COST): Promise<string> {
  const salt = randomBytes(SALT_BYTES);
  const key = await derive(password, salt, KEY_BYTES, cost);
  const fields = ["scrypt", cost.n, cost.r, cost.p, salt.toString("base64url"), key.toString("base64url")];
  return fields.join(":");
}

/** False for a wrong password and for anything that is not a good hash. It never throws. */
export async function verifyPassword(password: string, stored: string): Promise<boolean> {
  if (!HASH_FORMAT.test(stored)) return false;
  const [, n, r, p, salt, key] = stored.split(":");
  const cost = { n: Number(n), r: Number(r), p: Number(p) };
  const saltBytes = Buffer.from(salt, "base64url");
  const expected = Buffer.from(key, "base64url");
  if (!isAcceptable(cost) || saltBytes.length < 8 || expected.length < 16 || expected.length > 64) {
    return false;
  }
  try {
    const actual = await derive(password, saltBytes, expected.length, cost);
    return timingSafeEqual(actual, expected);
  } catch {
    return false;
  }
}
