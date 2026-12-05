const GROUPS = [
  "ABCDEFGHIJKLMNOPQRSTUVWXYZ",
  "abcdefghijklmnopqrstuvwxyz",
  "0123456789",
  "!@#$%&*_-+=",
] as const;

function randomIndex(max: number): number {
  if (!Number.isSafeInteger(max) || max < 1 || max > 4294967296) {
    throw new Error("INVALID_RANDOM_RANGE");
  }

  if (!globalThis.crypto?.getRandomValues) {
    throw new Error("SECURE_RANDOM_UNAVAILABLE");
  }

  const data = new Uint32Array(1);
  const range = 4294967296;
  const limit = range - (range % max);

  do {
    globalThis.crypto.getRandomValues(data);
  } while (data[0] >= limit);

  return data[0] % max;
}

export function generateStrongPassword(length = 24): string {
  if (!Number.isSafeInteger(length) || length < 14 || length > 64) {
    throw new Error("INVALID_PASSWORD_LENGTH");
  }

  const alphabet = GROUPS.join("");

  const result: string[] = GROUPS.map((group) => group[randomIndex(group.length)]);

  while (result.length < length) {
    result.push(alphabet[randomIndex(alphabet.length)]);
  }

  for (let i = result.length - 1; i > 0; i--) {
    const j = randomIndex(i + 1);

    const temp = result[i];
    result[i] = result[j];
    result[j] = temp;
  }

  return result.join("");
}

export function passwordComposition(password: string) {
  const classes = GROUPS.filter((group) =>
    Array.from(password).some((character) => group.includes(character)),
  ).length;

  const length = Array.from(password).length;

  const score = !password
    ? 0
    : length >= 20 && classes === 4
      ? 4
      : length >= 14 && classes >= 3
        ? 3
        : length >= 8 && classes >= 2
          ? 2
          : 1;

  return {
    length,
    classes,
    score,
  };
}

export type IdentifierMode = "numbers" | "letters" | "mixed";
export function generateIdentifier(
  mode: IdentifierMode,
  length: number,
  blocked: string[] = [],
): string {
  if (!Number.isSafeInteger(length) || length < 4 || length > 128)
    throw new Error("INVALID_LENGTH");
  const letters = GROUPS[0] + GROUPS[1],
    numbers = GROUPS[2];
  const alphabet =
    mode === "numbers"
      ? numbers
      : mode === "letters"
        ? letters
        : mode === "mixed"
          ? letters + numbers
          : "";
  if (!alphabet) throw new Error("INVALID_MODE");
  const denied = blocked.map((v) => v.trim().toLowerCase()).filter(Boolean);
  for (let attempt = 0; attempt < 256; attempt++) {
    const value = Array.from({ length }, () => alphabet[randomIndex(alphabet.length)]).join("");
    if (mode === "mixed" && (!/[A-Za-z]/.test(value) || !/[0-9]/.test(value))) continue;
    if (!denied.some((pattern) => value.toLowerCase().includes(pattern))) return value;
  }
  throw new Error("NO_VALID_IDENTIFIER");
}
