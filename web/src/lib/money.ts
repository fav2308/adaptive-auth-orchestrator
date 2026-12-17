import type { Money } from "./types";

/** Exact decimal sums of the API's money strings (4 places, like NUMERIC(12,4)); no float. */
const PLACES = 4;
const SCALE = 10n ** BigInt(PLACES);
const MONEY = /^(-)?(\d+)(?:\.(\d{1,4}))?$/;

function toUnits(amount: Money): bigint {
  const match = MONEY.exec(amount.trim());
  if (!match) throw new Error(`not a money amount: ${amount}`);
  const [, sign, whole, fraction = ""] = match;
  const units = BigInt(whole!) * SCALE + BigInt(fraction.padEnd(PLACES, "0"));
  return sign ? -units : units;
}

function fromUnits(units: bigint): Money {
  const negative = units < 0n;
  const abs = negative ? -units : units;
  const fraction = (abs % SCALE).toString().padStart(PLACES, "0");
  return `${negative ? "-" : ""}${abs / SCALE}.${fraction}`;
}

export function sumMoney(amounts: Iterable<Money>): Money {
  let total = 0n;
  for (const amount of amounts) total += toUnits(amount);
  return fromUnits(total);
}

export function isPositive(amount: Money): boolean {
  return toUnits(amount) > 0n;
}

export function absMoney(amount: Money): Money {
  const units = toUnits(amount);
  return fromUnits(units < 0n ? -units : units);
}

export function isNegative(amount: Money): boolean {
  return toUnits(amount) < 0n;
}
