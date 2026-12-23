/**
 * The client-side mirror of the server's `app-signals-v1` model (bank_sim
 * `domain/app_signals.py`, orchestrator `AppSignals`): every level is an allowlist, every value
 * is typed and ranged the same way, and the cross-field rules are the same. A payload that fails
 * here would fail there with 422 INVALID_APP_SIGNALS, so it is never sent.
 *
 * Errors name the path and the rule, never the value.
 */
import { SCHEMA_VERSION, type AppSignalsV1 } from './appSignals';
import { GEOHASH_PATTERN } from './geohash';
import { WIFI_HASH_PATTERN } from './hmac';

export const MAX_AGE_MS = 5 * 60 * 1000;
export const MAX_SKEW_MS = 30 * 1000;
export const SEMVER = /^(0|[1-9][0-9]{0,3})\.(0|[1-9][0-9]{0,3})\.(0|[1-9][0-9]{0,3})$/;
/** An aware ISO 8601 date-time (pydantic `AwareDatetime`): a `Z` or an offset is required. */
const AWARE_ISO = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d{1,6})?)?(Z|[+-]\d{2}:\d{2})$/;

export const SCENARIOS = ['travel', 'new_wifi', 'sim_swap', 'pix_burst', 'new_device'] as const;

export type Section = 'typing' | 'touch' | 'geo' | 'network' | 'device';
export const SECTIONS: readonly Section[] = ['typing', 'touch', 'geo', 'network', 'device'];

const ROOT_KEYS = ['schema_version', 'source', 'scenario', 'collected_at', ...SECTIONS];

export class InvalidSignalsError extends Error {
  constructor(
    public readonly path: string,
    public readonly rule: string,
  ) {
    super(`app_signals.${path}: ${rule}`);
    this.name = 'InvalidSignalsError';
  }
}

type Obj = Record<string, unknown>;

const present = (value: unknown) => value !== null && value !== undefined;

function isObject(value: unknown): value is Obj {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function keys(path: string, value: Obj, allowed: readonly string[]) {
  for (const key of Object.keys(value)) {
    if (!allowed.includes(key))
      throw new InvalidSignalsError(path ? `${path}.${key}` : key, 'not allowed');
  }
}

function int(path: string, value: unknown, low: number, high: number) {
  if (typeof value !== 'number' || !Number.isInteger(value)) {
    throw new InvalidSignalsError(path, 'must be an integer');
  }
  if (value < low || value > high) throw new InvalidSignalsError(path, `must be ${low}..${high}`);
}

function oneOf(path: string, value: unknown, options: readonly string[]) {
  if (typeof value !== 'string' || !options.includes(value)) {
    throw new InvalidSignalsError(path, `must be one of ${options.join('|')}`);
  }
}

function bool(path: string, value: unknown, nullable: boolean) {
  if (value === undefined || (nullable && value === null)) return;
  if (typeof value !== 'boolean') throw new InvalidSignalsError(path, 'must be a boolean');
}

function pattern(path: string, value: unknown, re: RegExp) {
  if (value === undefined || value === null) return;
  if (typeof value !== 'string' || !re.test(value)) {
    throw new InvalidSignalsError(path, 'bad format');
  }
}

function section(name: Section, value: unknown): void {
  if (value === undefined || value === null) return;
  if (!isObject(value)) throw new InvalidSignalsError(name, 'must be an object');
  switch (name) {
    case 'typing':
      keys(name, value, [
        'field',
        'sample_size',
        'interval_mean_ms',
        'interval_stdev_ms',
        'pasted',
      ]);
      oneOf('typing.field', value.field, ['password', 'pix_amount']);
      int('typing.sample_size', value.sample_size, 2, 256);
      int('typing.interval_mean_ms', value.interval_mean_ms, 0, 5000);
      int('typing.interval_stdev_ms', value.interval_stdev_ms, 0, 5000);
      if (typeof value.pasted !== 'boolean') {
        throw new InvalidSignalsError('typing.pasted', 'must be a boolean');
      }
      return;
    case 'touch':
      keys(name, value, ['tap_count', 'interval_mean_ms', 'interval_stdev_ms']);
      int('touch.tap_count', value.tap_count, 0, 1000);
      int('touch.interval_mean_ms', value.interval_mean_ms, 0, 10000);
      int('touch.interval_stdev_ms', value.interval_stdev_ms, 0, 10000);
      return;
    case 'geo':
      keys(name, value, ['geohash', 'permission']);
      oneOf('geo.permission', value.permission, ['granted', 'denied', 'unavailable']);
      pattern('geo.geohash', value.geohash, GEOHASH_PATTERN);
      if (present(value.geohash) && value.permission !== 'granted') {
        throw new InvalidSignalsError('geo.geohash', 'only with permission=granted');
      }
      return;
    case 'network':
      keys(name, value, ['kind', 'wifi_hash']);
      oneOf('network.kind', value.kind, ['wifi', 'cellular', 'offline', 'unknown']);
      pattern('network.wifi_hash', value.wifi_hash, WIFI_HASH_PATTERN);
      if (present(value.wifi_hash) && value.kind !== 'wifi') {
        throw new InvalidSignalsError('network.wifi_hash', 'only with kind=wifi');
      }
      return;
    case 'device':
      keys(name, value, ['platform', 'os_major', 'physical', 'rooted', 'app_version']);
      oneOf('device.platform', value.platform, ['ios', 'android']);
      int('device.os_major', value.os_major, 7, 99);
      bool('device.physical', value.physical, true);
      bool('device.rooted', value.rooted, true);
      if (present(value.rooted) && value.platform !== 'android') {
        throw new InvalidSignalsError('device.rooted', 'only on android');
      }
      if (typeof value.app_version !== 'string' || !SEMVER.test(value.app_version)) {
        throw new InvalidSignalsError('device.app_version', 'must be X.Y.Z');
      }
      return;
  }
}

/**
 * Throws `InvalidSignalsError` unless `value` is a valid `app-signals-v1` object. With `now`,
 * `collected_at` must also be fresh: at most 5 minutes old and 30 s ahead.
 */
export function validateAppSignals(value: unknown, now?: number): asserts value is AppSignalsV1 {
  if (!isObject(value)) throw new InvalidSignalsError('<root>', 'must be an object');
  keys('', value, ROOT_KEYS);
  if (value.schema_version !== SCHEMA_VERSION) {
    throw new InvalidSignalsError('schema_version', `must be ${SCHEMA_VERSION}`);
  }
  oneOf('source', value.source, ['device', 'scenario']);
  if (value.scenario !== undefined && value.scenario !== null) {
    oneOf('scenario', value.scenario, SCENARIOS);
  }
  if ((value.source === 'scenario') !== present(value.scenario)) {
    throw new InvalidSignalsError('scenario', 'required iff source=scenario');
  }
  if (typeof value.collected_at !== 'string' || !AWARE_ISO.test(value.collected_at)) {
    throw new InvalidSignalsError('collected_at', 'must be an aware ISO date-time');
  }
  const at = Date.parse(value.collected_at);
  if (Number.isNaN(at)) throw new InvalidSignalsError('collected_at', 'not a date');
  if (now !== undefined && (at < now - MAX_AGE_MS || at > now + MAX_SKEW_MS)) {
    throw new InvalidSignalsError('collected_at', 'not fresh');
  }
  for (const name of SECTIONS) section(name, value[name]);
}

/**
 * Keeps what is valid: a section that breaks the contract becomes null (unknown, never a
 * failure, ADR-0052 §5); if the envelope itself is invalid, nothing is sent.
 */
export function sanitizeAppSignals(candidate: AppSignalsV1, now: number): AppSignalsV1 | null {
  const out: Record<string, unknown> = { ...candidate };
  for (const name of SECTIONS) {
    try {
      section(name, out[name]);
    } catch {
      out[name] = null;
    }
  }
  try {
    validateAppSignals(out, now);
    return out as unknown as AppSignalsV1;
  } catch {
    return null;
  }
}
