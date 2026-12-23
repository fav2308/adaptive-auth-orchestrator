/**
 * Money is a decimal string in BRL on the wire ("150.00"; bank/README). It is never turned
 * into a float: digits are grouped by hand, so "12500.10" stays exactly R$ 12.500,10.
 * Output matches Intl's BRL currency format (voice-and-tone.md §11):
 * pt-BR "R$ 1.234,56" (no-break space), en-US "R$1,234.56".
 */
import type { Locale } from '../i18n';

const DECIMAL = /^(-)?(\d+)(?:\.(\d{1,2}))?$/;
const NBSP = '\u00A0';

export class InvalidMoneyError extends Error {
  constructor() {
    super('not a decimal money string');
    this.name = 'InvalidMoneyError';
  }
}

export interface MoneyParts {
  negative: boolean;
  /** Integer part without leading zeros (at least "0"). */
  units: string;
  /** Always two digits. */
  cents: string;
}

export function parseMoney(value: string): MoneyParts {
  const match = DECIMAL.exec(value.trim());
  if (!match) throw new InvalidMoneyError();
  const units = (match[2] ?? '0').replace(/^0+(?=\d)/, '');
  const cents = (match[3] ?? '').padEnd(2, '0');
  const zero = /^0+$/.test(units) && cents === '00';
  return { negative: Boolean(match[1]) && !zero, units, cents };
}

function group(units: string, separator: string): string {
  return units.replace(/\B(?=(\d{3})+(?!\d))/g, separator);
}

export function formatBRL(value: string, locale: Locale): string {
  const { negative, units, cents } = parseMoney(value);
  const sign = negative ? '-' : '';
  if (locale === 'pt-BR') return `${sign}R$${NBSP}${group(units, '.')},${cents}`;
  return `${sign}R$${group(units, ',')}.${cents}`;
}

/** The hidden balance (voice-and-tone.md §11: "R$ ••••" in both locales). */
export const HIDDEN_MONEY = `R$${NBSP}••••`;
