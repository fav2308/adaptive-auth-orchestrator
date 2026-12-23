/**
 * `app-signals-v1` (ADR-0052 §2): the only derived signals that may leave the phone.
 *
 * `DeviceSignalsBuilder` (builder.ts) fills it from the sensors or a demo scenario, and
 * `validateAppSignals` (schema.ts) checks it against the server's model before it is sent.
 * Anything outside this shape (`lat`, `ssid`, `keys`, ...) is refused by the bank with
 * 422 INVALID_APP_SIGNALS, and `assertAllowedSignals` refuses it here first.
 */
export const SCHEMA_VERSION = 'app-signals-v1' as const;

export type DemoScenario = 'travel' | 'new_wifi' | 'sim_swap' | 'pix_burst' | 'new_device';

export interface TypingSignals {
  field: 'password' | 'pix_amount';
  sample_size: number;
  interval_mean_ms: number;
  interval_stdev_ms: number;
  pasted: boolean;
}

export interface TouchSignals {
  tap_count: number;
  interval_mean_ms: number;
  interval_stdev_ms: number;
}

export interface GeoSignals {
  geohash?: string | null;
  permission: 'granted' | 'denied' | 'unavailable';
}

export interface NetworkSignals {
  kind: 'wifi' | 'cellular' | 'offline' | 'unknown';
  wifi_hash?: string | null;
}

export interface DeviceSignals {
  platform: 'ios' | 'android';
  os_major: number;
  physical: boolean | null;
  rooted: boolean | null;
  app_version: string;
}

export interface AppSignalsV1 {
  schema_version: typeof SCHEMA_VERSION;
  source: 'device' | 'scenario';
  scenario?: DemoScenario | null;
  collected_at: string;
  typing?: TypingSignals | null;
  touch?: TouchSignals | null;
  geo?: GeoSignals | null;
  network?: NetworkSignals | null;
  device?: DeviceSignals | null;
}

/** Which decision the signals ride on (they never ride on challenge answers). */
export type SignalFlow = 'login' | 'binding' | 'onboarding' | 'pix' | 'credit';

export interface AppSignalsBuilder {
  /** The signals for one user action, or `null` to send none. Built once per action, so a
   * retry with the same Idempotency-Key resends the exact same body. */
  build(flow: SignalFlow, scenarioOverride?: { id: DemoScenario }): Promise<AppSignalsV1 | null>;
}

/** Sends none (the field is omitted): tests and tools that need no signals. */
export const noSignals: AppSignalsBuilder = {
  build: async () => null,
};

/** The allowlist of ADR-0052 §2, by level. */
const ALLOWED: Record<string, readonly string[]> = {
  '': [
    'schema_version',
    'source',
    'scenario',
    'collected_at',
    'typing',
    'touch',
    'geo',
    'network',
    'device',
  ],
  typing: ['field', 'sample_size', 'interval_mean_ms', 'interval_stdev_ms', 'pasted'],
  touch: ['tap_count', 'interval_mean_ms', 'interval_stdev_ms'],
  geo: ['geohash', 'permission'],
  network: ['kind', 'wifi_hash'],
  device: ['platform', 'os_major', 'physical', 'rooted', 'app_version'],
};

export class ForbiddenSignalError extends Error {
  constructor(public readonly path: string) {
    super(`field not allowed in app_signals: ${path}`);
    this.name = 'ForbiddenSignalError';
  }
}

/** Throws on any key outside the allowlist (the error names the path, never a value). */
export function assertAllowedSignals(signals: unknown): void {
  if (signals === null || signals === undefined) return;
  if (typeof signals !== 'object') throw new ForbiddenSignalError('<root>');
  for (const [key, value] of Object.entries(signals)) {
    if (!ALLOWED['']!.includes(key)) throw new ForbiddenSignalError(key);
    if (value !== null && typeof value === 'object') {
      const allowed = ALLOWED[key];
      if (!allowed) throw new ForbiddenSignalError(key);
      for (const inner of Object.keys(value)) {
        if (!allowed.includes(inner)) throw new ForbiddenSignalError(`${key}.${inner}`);
      }
    }
  }
}
