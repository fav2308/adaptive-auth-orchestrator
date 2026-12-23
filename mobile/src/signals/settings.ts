/**
 * The person's choices about signals, on this install (secure-store; booleans only, never a
 * reading): the ONB-02 consent, the switches of SEC-40 (location, Wi-Fi hash, rhythm; on by
 * default, ONB-12) and which permission explainers were already shown (ONB-11/12).
 */
import { base64UrlDecode, base64UrlEncode } from '../device/encoding';
import type { SecureStorePort } from '../device/ports';

export const SIGNAL_KEYS = {
  consent: 'orla.consent.privacy',
  geo: 'orla.signals.geo',
  wifi: 'orla.signals.wifi',
  rhythm: 'orla.signals.rhythm',
  explainedLocation: 'orla.explainer.location',
  explainedRhythm: 'orla.explainer.rhythm',
  wifiSalt: 'orla.wifi_salt',
} as const;

export interface SignalPrefs {
  geo: boolean;
  wifi: boolean;
  rhythm: boolean;
}

export type Explainer = 'location' | 'rhythm';

export interface SettingsState {
  consent: boolean;
  prefs: SignalPrefs;
  explained: Record<Explainer, boolean>;
}

type Listener = (state: SettingsState) => void;

export class SignalSettings {
  private listeners = new Set<Listener>();

  private constructor(
    private readonly store: SecureStorePort,
    private state: SettingsState,
  ) {}

  static async load(store: SecureStorePort): Promise<SignalSettings> {
    const read = async (key: string, fallback: boolean) => {
      const value = await store.get(key);
      return value === null ? fallback : value === '1';
    };
    return new SignalSettings(store, {
      consent: await read(SIGNAL_KEYS.consent, false),
      prefs: {
        geo: await read(SIGNAL_KEYS.geo, true),
        wifi: await read(SIGNAL_KEYS.wifi, true),
        rhythm: await read(SIGNAL_KEYS.rhythm, true),
      },
      explained: {
        location: await read(SIGNAL_KEYS.explainedLocation, false),
        rhythm: await read(SIGNAL_KEYS.explainedRhythm, false),
      },
    });
  }

  get current(): SettingsState {
    return this.state;
  }

  get prefs(): SignalPrefs {
    return this.state.prefs;
  }

  subscribe(listener: Listener): () => void {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  private update(next: SettingsState) {
    this.state = next;
    for (const listener of this.listeners) listener(next);
  }

  async acceptConsent(): Promise<void> {
    await this.store.set(SIGNAL_KEYS.consent, '1');
    this.update({ ...this.state, consent: true });
  }

  async setPref(name: keyof SignalPrefs, on: boolean): Promise<void> {
    await this.store.set(SIGNAL_KEYS[name], on ? '1' : '0');
    this.update({ ...this.state, prefs: { ...this.state.prefs, [name]: on } });
  }

  async markExplained(which: Explainer): Promise<void> {
    await this.store.set(
      which === 'location' ? SIGNAL_KEYS.explainedLocation : SIGNAL_KEYS.explainedRhythm,
      '1',
    );
    this.update({ ...this.state, explained: { ...this.state.explained, [which]: true } });
  }

  /**
   * Typing and touch are measured only after the ONB-02 consent and once ONB-12 explained
   * them, and while its switch is on (ADR-0052 §7, ONB-12 "explained here before use").
   */
  rhythmActive(): boolean {
    return this.state.consent && this.state.explained.rhythm && this.state.prefs.rhythm;
  }

  /** The next permission explainer to show after a login on this install, if any. */
  pendingExplainer(): Explainer | null {
    if (!this.state.explained.location) return 'location';
    if (!this.state.explained.rhythm) return 'rhythm';
    return null;
  }
}

/** The Wi-Fi salt: 32 random bytes per install (q10), created on first use, never sent. */
export async function loadOrCreateSalt(
  store: SecureStorePort,
  randomBytes: (n: number) => Uint8Array,
): Promise<Uint8Array> {
  const saved = await store.get(SIGNAL_KEYS.wifiSalt);
  if (saved) {
    try {
      const bytes = base64UrlDecode(saved);
      if (bytes.length === 32) return bytes;
    } catch {
      // a corrupt salt is replaced: networks look new once, which is safe
    }
  }
  const salt = randomBytes(32);
  await store.set(SIGNAL_KEYS.wifiSalt, base64UrlEncode(salt));
  return salt;
}
