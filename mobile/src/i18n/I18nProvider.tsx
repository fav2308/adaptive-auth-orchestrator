import { getLocales } from 'expo-localization';
import { createContext, useContext, useMemo, type ReactNode } from 'react';

import { createTranslator, resolveLocale, type Locale, type Translator } from './index';

const I18nContext = createContext<Translator>(createTranslator('pt-BR'));

export function deviceLocale(): Locale {
  try {
    return resolveLocale(getLocales().map((l) => l.languageTag));
  } catch {
    return 'pt-BR';
  }
}

export function I18nProvider({ children, locale }: { children: ReactNode; locale?: Locale }) {
  const resolved = locale ?? deviceLocale();
  const translator = useMemo(() => createTranslator(resolved), [resolved]);
  return <I18nContext.Provider value={translator}>{children}</I18nContext.Provider>;
}

export function useI18n(): Translator {
  return useContext(I18nContext);
}
