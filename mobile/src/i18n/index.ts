/**
 * Copy from the copywriter's files (docs/design/mobile/copy, copied here verbatim), ICU
 * MessageFormat through intl-messageformat. Keys are typed from pt-BR.json, the reference.
 */
import { IntlMessageFormat } from 'intl-messageformat';

import enUS from './en-US.json';
import ptBR from './pt-BR.json';

export type Locale = 'pt-BR' | 'en-US';
export type CopyKey = keyof typeof ptBR;
export type Params = Record<string, string | number>;

export const DEFAULT_LOCALE: Locale = 'pt-BR';

/** What `t` shows for a key that is in neither file. */
export const MISSING_KEY_FALLBACK = 'common.error.generic.title' satisfies keyof typeof ptBR;

const WHY_CATEGORIES = [
  'new_device',
  'new_place',
  'high_value',
  'recent_change',
  'new_account',
  'protection_mode',
  'security_floor',
] as const;

/**
 * The sentence for a `why_category` from the bank. An unknown or missing category is
 * `protection_mode`, as the bank does for an unknown set of reason codes (ADR-0052, 5.3).
 *
 * `security_floor` (5.7 Q9) is the routine floor; its sentence speaks of "este Pix", so
 * outside a Pix (`pix: false`) it keeps the sentence the floor had before, `protection_mode`.
 */
export function whyKey(category: unknown, { pix = true }: { pix?: boolean } = {}): CopyKey {
  const known = WHY_CATEGORIES.find((c) => c === category);
  if (known === 'security_floor' && !pix) return 'common.why.protection_mode';
  return `common.why.${known ?? 'protection_mode'}`;
}

const CATALOGS: Record<Locale, Record<CopyKey, string>> = {
  'pt-BR': ptBR,
  'en-US': enUS,
};

/** The app's locale from the device's preferred language tags; pt-BR for anything else. */
export function resolveLocale(tags: readonly (string | null | undefined)[]): Locale {
  for (const tag of tags) {
    const lower = (tag ?? '').toLowerCase();
    if (lower.startsWith('pt')) return 'pt-BR';
    if (lower.startsWith('en')) return 'en-US';
  }
  return DEFAULT_LOCALE;
}

/**
 * Plural rules for our two locales (CLDR: pt "one" for i = 0..1, en "one" for exactly 1).
 * Used when the JS engine has no Intl.PluralRules, so ICU plurals never crash on Hermes.
 */
export class FallbackPluralRules {
  constructor(private readonly locale: string) {}

  select(n: number): Intl.LDMLPluralRule {
    const integer = Number.isInteger(n);
    if (this.locale.startsWith('pt')) return Math.trunc(Math.abs(n)) <= 1 ? 'one' : 'other';
    return integer && n === 1 ? 'one' : 'other';
  }

  resolvedOptions(): Intl.ResolvedPluralRulesOptions {
    return {
      locale: this.locale,
      pluralCategories: ['one', 'other'],
      type: 'cardinal',
      minimumIntegerDigits: 1,
      minimumFractionDigits: 0,
      maximumFractionDigits: 3,
    } as Intl.ResolvedPluralRulesOptions;
  }
}

/**
 * intl-messageformat needs a global Intl.PluralRules for `{n, plural, ...}`. Engines without
 * it (older Hermes builds) get the two-locale fallback above; a native one is never replaced.
 */
export function ensurePluralRules(): void {
  if (typeof Intl === 'undefined' || typeof Intl.PluralRules === 'function') return;
  const Shim = function PluralRules(this: unknown, locales?: string | string[]) {
    const locale = Array.isArray(locales) ? locales[0] : locales;
    return new FallbackPluralRules(locale ?? DEFAULT_LOCALE);
  } as unknown as typeof Intl.PluralRules;
  Object.assign(Shim, { supportedLocalesOf: (l: string | string[]) => [l].flat() });
  Object.defineProperty(Intl, 'PluralRules', { value: Shim, configurable: true, writable: true });
}

export interface Translator {
  locale: Locale;
  t: (key: CopyKey, params?: Params) => string;
}

export function createTranslator(locale: Locale): Translator {
  ensurePluralRules();
  const catalog = CATALOGS[locale];
  const cache = new Map<CopyKey, IntlMessageFormat>();
  const t = (key: CopyKey, params?: Params): string => {
    let message = cache.get(key);
    if (message === undefined) {
      // A key missing from both files never shows as a raw key: a safe generic text instead.
      const source = catalog[key] ?? CATALOGS[DEFAULT_LOCALE][key] ?? catalog[MISSING_KEY_FALLBACK];
      message = new IntlMessageFormat(source, locale);
      cache.set(key, message);
    }
    return String(message.format(params));
  };
  return { locale, t };
}

export function catalog(locale: Locale): Readonly<Record<string, string>> {
  return CATALOGS[locale];
}
