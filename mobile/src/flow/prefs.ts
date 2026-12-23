/**
 * "Você" preferences (showcase.md SHW-50, working parts): appearance and language, applied at
 * once and kept on the phone only (secure-store, like the other app settings).
 */
import type { SecureStorePort } from '../device/ports';
import type { Locale } from '../i18n';
import type { ThemeName } from '../theme/tokens';

export type ThemePref = 'system' | ThemeName;

export interface Prefs {
  theme: ThemePref;
  /** null: the phone's language. */
  locale: Locale | null;
}

export const PREF_KEYS = { theme: 'orla.pref.theme', locale: 'orla.pref.locale' } as const;

type Listener = (prefs: Prefs) => void;

export class AppPrefs {
  private listeners = new Set<Listener>();

  private constructor(
    private readonly store: SecureStorePort,
    private state: Prefs,
  ) {}

  static async load(store: SecureStorePort): Promise<AppPrefs> {
    const read = async (key: string) => {
      try {
        return await store.get(key);
      } catch {
        return null;
      }
    };
    const theme = await read(PREF_KEYS.theme);
    const locale = await read(PREF_KEYS.locale);
    return new AppPrefs(store, {
      theme: theme === 'light' || theme === 'dark' ? theme : 'system',
      locale: locale === 'pt-BR' || locale === 'en-US' ? locale : null,
    });
  }

  get current(): Prefs {
    return this.state;
  }

  async setTheme(theme: ThemePref): Promise<void> {
    this.update({ ...this.state, theme });
    await this.store.set(PREF_KEYS.theme, theme);
  }

  async setLocale(locale: Locale): Promise<void> {
    this.update({ ...this.state, locale });
    await this.store.set(PREF_KEYS.locale, locale);
  }

  subscribe(listener: Listener): () => void {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  private update(next: Prefs) {
    this.state = next;
    for (const listener of this.listeners) listener(next);
  }
}
