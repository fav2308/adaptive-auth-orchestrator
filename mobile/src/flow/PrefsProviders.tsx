import { useEffect, useState, type ReactNode } from 'react';

import { I18nProvider } from '../i18n/I18nProvider';
import { ThemeProvider } from '../theme';
import { useServices } from './AppServices';

/** Applies "Você > Aparência / Idioma" at once, over the OS defaults. */
export function PrefsProviders({ children }: { children: ReactNode }) {
  const { prefs } = useServices();
  const [current, setCurrent] = useState(prefs.current);
  useEffect(() => prefs.subscribe(setCurrent), [prefs]);
  return (
    <ThemeProvider name={current.theme === 'system' ? undefined : current.theme}>
      <I18nProvider locale={current.locale ?? undefined}>{children}</I18nProvider>
    </ThemeProvider>
  );
}
