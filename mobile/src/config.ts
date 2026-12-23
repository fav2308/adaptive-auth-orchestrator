/**
 * Build-time configuration. Expo inlines `EXPO_PUBLIC_*` variables into the bundle, so only
 * public values may live here: the bank's base URL, the operator dashboard's URL (a link only)
 * and the demo panel flag. The orchestrator key never ships in the app (ADR-0052 §1).
 *
 * Expo inlines only literal `process.env.EXPO_PUBLIC_<NAME>` member expressions, so each
 * variable is read by name in `publicEnv()` (passing `process.env` around would read nothing on
 * a phone).
 */
import Constants from 'expo-constants';

export const DEFAULT_BANK_URL = 'http://localhost:8100';
export const DEFAULT_DASHBOARD_URL = 'http://localhost:3000';

export type PublicEnv = Record<string, string | undefined>;

export function publicEnv(): PublicEnv {
  return {
    EXPO_PUBLIC_BANK_URL: process.env.EXPO_PUBLIC_BANK_URL,
    EXPO_PUBLIC_DASHBOARD_URL: process.env.EXPO_PUBLIC_DASHBOARD_URL,
    EXPO_PUBLIC_DEMO_PANEL: process.env.EXPO_PUBLIC_DEMO_PANEL,
  };
}

function url(value: string | undefined, fallback: string): string {
  const trimmed = value?.trim();
  return trimmed ? trimmed.replace(/\/+$/, '') : fallback;
}

export function bankUrl(env: PublicEnv = publicEnv()): string {
  return url(env.EXPO_PUBLIC_BANK_URL, DEFAULT_BANK_URL);
}

/** The operator dashboard (decision explorer links from the demo panel). A link, no key. */
export function dashboardUrl(env: PublicEnv = publicEnv()): string {
  return url(env.EXPO_PUBLIC_DASHBOARD_URL, DEFAULT_DASHBOARD_URL);
}

/**
 * The demo panel build flag (demo-panel.md Q-D1). The panel also needs the bank to report demo
 * mode; `EXPO_PUBLIC_DEMO_PANEL=0` turns it off in a build whatever the bank says.
 */
export function demoPanelFlag(env: PublicEnv = publicEnv()): boolean {
  return env.EXPO_PUBLIC_DEMO_PANEL?.trim() !== '0';
}

export function appVersion(): string {
  return Constants.expoConfig?.version ?? '0.0.0';
}
