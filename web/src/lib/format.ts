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
