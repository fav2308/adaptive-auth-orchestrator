import { createContext, useContext, useMemo, type ReactNode } from 'react';
import { useColorScheme } from 'react-native';

import { brand, color, type ColorTokens, type ThemeName } from './tokens';

export interface Theme {
  name: ThemeName;
  colors: ColorTokens;
  /** The brand spark for this theme (never a state colour). */
  pitaya: string;
}

export function themeFor(name: ThemeName): Theme {
  return { name, colors: color[name], pitaya: brand.pitaya[name] };
}

const ThemeContext = createContext<Theme>(themeFor('light'));

/** Light or dark from the OS setting (both themes are first-class, tokens.ts). */
export function ThemeProvider({ children, name }: { children: ReactNode; name?: ThemeName }) {
  const scheme = useColorScheme();
  const resolved: ThemeName = name ?? (scheme === 'dark' ? 'dark' : 'light');
  const theme = useMemo(() => themeFor(resolved), [resolved]);
  return <ThemeContext.Provider value={theme}>{children}</ThemeContext.Provider>;
}

export function useTheme(): Theme {
  return useContext(ThemeContext);
}
