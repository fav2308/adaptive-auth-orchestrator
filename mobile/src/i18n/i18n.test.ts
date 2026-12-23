import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { IntlMessageFormat } from 'intl-messageformat';

import {
  catalog,
  createTranslator,
  FallbackPluralRules,
  resolveLocale,
  whyKey,
  type CopyKey,
} from './index';
import enUS from './en-US.json';
import ptBR from './pt-BR.json';

const DOCS = join(__dirname, '..', '..', '..', 'docs', 'design', 'mobile', 'copy');
const docs = (name: string): Record<string, string> =>
  JSON.parse(readFileSync(join(DOCS, name), 'utf8'));

describe('copy files', () => {
  it.each([
    ['pt-BR.json', ptBR],
    ['en-US.json', enUS],
  ])('%s has exactly the key set of the copywriter file in docs', (name, app) => {
    expect(Object.keys(app).sort()).toEqual(Object.keys(docs(name)).sort());
  });

  it.each([
    ['pt-BR.json', ptBR],
    ['en-US.json', enUS],
  ])('%s is the copywriter text, unchanged', (name, app) => {
    expect(app).toEqual(docs(name));
  });

  it('pt-BR and en-US have the same keys', () => {
    expect(Object.keys(enUS).sort()).toEqual(Object.keys(ptBR).sort());
  });

  it('every message is valid ICU and uses the same placeholders in both locales', () => {
    const args = (m: IntlMessageFormat) =>
      JSON.stringify(m.getAst())
        .match(/"value":"[a-z_]+","type":[1-6]/g)
        ?.sort() ?? [];
    for (const key of Object.keys(ptBR) as (keyof typeof ptBR)[]) {
      const pt = new IntlMessageFormat(ptBR[key], 'pt-BR');
      const en = new IntlMessageFormat(enUS[key], 'en-US');
      expect([key, args(en)]).toEqual([key, args(pt)]);
    }
  });
});

describe('locale', () => {
  it.each([
    [['pt-BR'], 'pt-BR'],
    [['pt-PT'], 'pt-BR'],
    [['en-GB'], 'en-US'],
    [['en-US'], 'en-US'],
    [['fr-FR', 'en-US'], 'en-US'],
    [['de-DE'], 'pt-BR'],
    [[], 'pt-BR'],
    [[null, undefined], 'pt-BR'],
  ])('%j resolves to %s', (tags, expected) => {
    expect(resolveLocale(tags)).toBe(expected);
  });
});

describe('translator', () => {
  it('formats placeholders', () => {
    expect(createTranslator('pt-BR').t('login.unlock.greeting', { first_name: 'Marina' })).toBe(
      'Olá, Marina',
    );
    expect(createTranslator('en-US').t('login.unlock.greeting', { first_name: 'Marina' })).toBe(
      'Hi, Marina',
    );
  });

  it('formats ICU plurals', () => {
    const { t } = createTranslator('pt-BR');
    expect(t('chal.password.wrong', { n: 1 })).toBe('Senha incorreta. Você tem mais 1 tentativa.');
    expect(t('chal.password.wrong', { n: 2 })).toBe('Senha incorreta. Você tem mais 2 tentativas.');
  });

  it('uses fallback plural rules when the engine has none (Hermes)', () => {
    const original = Intl.PluralRules;
    // Simulate an engine without Intl.PluralRules.
    Reflect.deleteProperty(Intl, 'PluralRules');
    try {
      const pt = createTranslator('pt-BR');
      expect(pt.t('chal.otp.wrong', { n: 1 })).toContain('1 tentativa.');
      expect(pt.t('chal.otp.wrong', { n: 2 })).toContain('2 tentativas.');
      const en = createTranslator('en-US');
      expect(en.t('chal.otp.wrong', { n: 1 })).toContain('1 more try.');
      expect(en.t('chal.otp.wrong', { n: 2 })).toContain('2 more tries.');
    } finally {
      Object.defineProperty(Intl, 'PluralRules', {
        value: original,
        configurable: true,
        writable: true,
      });
    }
  });

  it('fallback plural rules follow CLDR for pt and en', () => {
    const pt = new FallbackPluralRules('pt-BR');
    expect([0, 1, 1.5, 2].map((n) => pt.select(n))).toEqual(['one', 'one', 'one', 'other']);
    const en = new FallbackPluralRules('en-US');
    expect([0, 1, 1.5, 2].map((n) => en.select(n))).toEqual(['other', 'one', 'other', 'other']);
    expect(en.resolvedOptions().pluralCategories).toEqual(['one', 'other']);
  });

  it('exposes the catalog', () => {
    expect(catalog('en-US')['common.brand.line']).toBe('Protection without the hassle.');
  });
});

describe('safe fallbacks', () => {
  it('a key in neither file renders generic copy, never the raw key', () => {
    const { t } = createTranslator('pt-BR');
    const text = t('no.such.key' as CopyKey);
    expect(text).toBe('Algo não saiu como esperado');
    expect(text).not.toContain('no.such.key');
    expect(createTranslator('en-US').t('no.such.key' as CopyKey)).not.toContain('no.such');
  });

  it.each([
    ['new_place', 'common.why.new_place'],
    ['protection_mode', 'common.why.protection_mode'],
    ['DEVICE_EMULATOR', 'common.why.protection_mode'],
    ['something_new', 'common.why.protection_mode'],
    [null, 'common.why.protection_mode'],
    [undefined, 'common.why.protection_mode'],
    ['security_floor', 'common.why.security_floor'],
  ])('why %j → %s', (category, key) => {
    expect(whyKey(category)).toBe(key);
  });

  it('the floor sentence speaks of Pix: outside a Pix it stays protection_mode', () => {
    expect(whyKey('security_floor', { pix: true })).toBe('common.why.security_floor');
    expect(whyKey('security_floor', { pix: false })).toBe('common.why.protection_mode');
    expect(whyKey('new_place', { pix: false })).toBe('common.why.new_place');
  });
});
