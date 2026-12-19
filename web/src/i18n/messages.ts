import { enUS } from "./en-US";
import { ptBR, type Messages } from "./pt-BR";

export const LOCALES = ["pt-BR", "en-US"] as const;
export type Locale = (typeof LOCALES)[number];
export const DEFAULT_LOCALE: Locale = "pt-BR";
/** Cookie that keeps the chosen language (not personal data; one year). */
export const LOCALE_COOKIE = "aao_locale";

const DICTIONARIES: Record<Locale, Messages> = { "pt-BR": ptBR, "en-US": enUS };

export function isLocale(value: unknown): value is Locale {
  return typeof value === "string" && (LOCALES as readonly string[]).includes(value);
}

export function messagesFor(locale: Locale): Messages {
  return DICTIONARIES[locale];
}

/** The other language: the switch only ever toggles between the two. */
export function otherLocale(locale: Locale): Locale {
  return locale === "pt-BR" ? "en-US" : "pt-BR";
}

/**
 * The language to show: the saved choice, else the browser's preference (Portuguese of any
 * region → pt-BR, any other language → en-US), else pt-BR.
 */
export function resolveLocale(saved: string | undefined, acceptLanguage: string | null): Locale {
  if (isLocale(saved)) return saved;
  const first = acceptLanguage
    ?.split(",")
    .map((part) => part.split(";")[0]?.trim().toLowerCase())
    .find((tag) => tag && tag !== "*");
  if (!first) return DEFAULT_LOCALE;
  return first.startsWith("pt") ? "pt-BR" : "en-US";
}

/** Replace `{name}` placeholders; an unknown placeholder is left as is. */
export function format(template: string, values: Record<string, string | number>): string {
  return template.replace(/\{(\w+)\}/g, (match, name: string) =>
    name in values ? String(values[name]) : match,
  );
}

export type { Messages };
