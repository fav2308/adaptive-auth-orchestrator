import type { Locale } from "@/i18n/messages";

/** Times are shown in Brasília, the budget and Pix-deadline clock of the platform. */
export const TIME_ZONE = "America/Sao_Paulo";

/**
 * BRL in the reader's language. The API sends money as a decimal string; it is formatted as a
 * string so no float ever touches it.
 */
export function formatBRL(amount: string, locale: Locale, fractionDigits = 2): string {
  const formatter = new Intl.NumberFormat(locale, {
    style: "currency",
    currency: "BRL",
    minimumFractionDigits: fractionDigits,
    maximumFractionDigits: fractionDigits,
  });
  // `format` takes a decimal string exactly (Intl.NumberFormat v3); the cast is for old typings.
  return formatter.format(amount as unknown as number);
}

export function formatDateTime(iso: string, locale: Locale): string {
  return new Intl.DateTimeFormat(locale, {
    dateStyle: "short",
    timeStyle: "short",
    timeZone: TIME_ZONE,
  }).format(new Date(iso));
}

/** A count or a decimal string (percent, tokens) in the reader's language. */
export function formatNumber(value: string | number, locale: Locale, maxFractionDigits = 0): string {
  return new Intl.NumberFormat(locale, { maximumFractionDigits: maxFractionDigits }).format(
    value as number,
  );
}

const UNITS: [Intl.RelativeTimeFormatUnit, number][] = [
  ["day", 86_400_000],
  ["hour", 3_600_000],
  ["minute", 60_000],
];

/** "em 25 minutos" / "in 25 minutes", "há 2 horas" / "2 hours ago", from `now`. */
export function formatRelative(iso: string, now: Date, locale: Locale): string {
  const diff = new Date(iso).getTime() - now.getTime();
  const formatter = new Intl.RelativeTimeFormat(locale, { numeric: "auto" });
  for (const [unit, ms] of UNITS) {
    if (Math.abs(diff) >= ms || unit === "minute") {
      return formatter.format(Math.trunc(diff / ms), unit);
    }
  }
  return formatter.format(0, "minute"); // unreachable: minute is the last unit
}

/** A duration in milliseconds: two decimals under 1 ms, one decimal under 100 ms, then whole. */
export function formatMs(value: number, locale: Locale): string {
  const digits = value < 1 ? 2 : value < 100 ? 1 : 0;
  const number = new Intl.NumberFormat(locale, { maximumFractionDigits: digits }).format(value);
  return `${number} ms`;
}
