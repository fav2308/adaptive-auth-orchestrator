import { render, type RenderOptions } from '@testing-library/react-native';
import type { ReactElement } from 'react';

import type { Locale } from '../i18n';
import { I18nProvider } from '../i18n/I18nProvider';
import { ThemeProvider } from '../theme';
import type { ThemeName } from '../theme/tokens';

export async function renderScreen(
  ui: ReactElement,
  {
    locale = 'pt-BR',
    theme = 'light',
    ...options
  }: { locale?: Locale; theme?: ThemeName } & RenderOptions = {},
) {
  return await render(
    <ThemeProvider name={theme}>
      <I18nProvider locale={locale}>{ui}</I18nProvider>
    </ThemeProvider>,
    options,
  );
}
