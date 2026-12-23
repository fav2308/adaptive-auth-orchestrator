/**
 * Build-time configuration. Expo inlines `EXPO_PUBLIC_*` variables into the bundle, so only
 * public values may live here: the bank's base URL. The orchestrator key never ships in the
 * app (ADR-0052 §1).
 */
import Constants from 'expo-constants';

export const DEFAULT_BANK_URL = 'http://localhost:8100';

export function bankUrl(env: Record<string, string | undefined> = process.env): string {
  const value = env.EXPO_PUBLIC_BANK_URL?.trim();
  return value ? value.replace(/\/+$/, '') : DEFAULT_BANK_URL;
}

export function appVersion(): string {
  return Constants.expoConfig?.version ?? '0.0.0';
}
