/**
 * The install's device credential (ADR-0052 §1, bank/README):
 * - `install_id`: UUIDv4, created on first launch;
 * - `device_secret`: 32 random bytes, base64url without padding (43 characters);
 * both kept in expo-secure-store. The secret leaves the phone only on binding (and
 * onboarding); at login the app sends `device_secret_sha256`, the lowercase hex SHA-256 of
 * the raw 32 bytes (not of the base64url text).
 */
import { base64UrlDecode, base64UrlEncode, toHex } from './encoding';
import type { CryptoPort, SecureStorePort } from './ports';

export const STORE_KEYS = {
  installId: 'orla.install_id',
  deviceSecret: 'orla.device_secret',
  account: 'orla.account',
  balanceHidden: 'orla.balance_hidden',
} as const;

export const SECRET_BYTES = 32;
const UUID_V4 = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
const SECRET = /^[A-Za-z0-9_-]{43}$/;

export interface DeviceCredential {
  installId: string;
  /** Sent only to binding and onboarding. */
  deviceSecret: string;
  /** Sent at login. */
  deviceSecretSha256: string;
}

export async function secretDigest(secret: string, crypto: CryptoPort): Promise<string> {
  const raw = base64UrlDecode(secret);
  if (raw.length !== SECRET_BYTES) throw new Error('device secret must be 32 bytes');
  return toHex(await crypto.sha256(raw));
}

export function newDeviceSecret(crypto: CryptoPort): string {
  const bytes = crypto.randomBytes(SECRET_BYTES);
  if (bytes.length !== SECRET_BYTES) throw new Error('random source returned the wrong size');
  return base64UrlEncode(bytes);
}

/** Loads the credential, creating (or repairing) it on first launch. */
export async function loadOrCreateCredential(
  store: SecureStorePort,
  crypto: CryptoPort,
): Promise<DeviceCredential> {
  let installId = await store.get(STORE_KEYS.installId);
  let deviceSecret = await store.get(STORE_KEYS.deviceSecret);
  if (!installId || !UUID_V4.test(installId) || !deviceSecret || !SECRET.test(deviceSecret)) {
    // Both are created together: a half-written pair is replaced, so the install binds again.
    installId = crypto.randomUUID();
    deviceSecret = newDeviceSecret(crypto);
    await store.set(STORE_KEYS.installId, installId);
    await store.set(STORE_KEYS.deviceSecret, deviceSecret);
    await store.remove(STORE_KEYS.account);
  }
  return {
    installId,
    deviceSecret,
    deviceSecretSha256: await secretDigest(deviceSecret, crypto),
  };
}

/** The customer last signed in on this install (handle and first name only, both synthetic). */
export interface RememberedAccount {
  handle: string;
  firstName: string;
}

export async function loadAccount(store: SecureStorePort): Promise<RememberedAccount | null> {
  const raw = await store.get(STORE_KEYS.account);
  if (!raw) return null;
  try {
    const parsed: unknown = JSON.parse(raw);
    if (
      typeof parsed === 'object' &&
      parsed !== null &&
      typeof (parsed as RememberedAccount).handle === 'string' &&
      typeof (parsed as RememberedAccount).firstName === 'string'
    ) {
      const { handle, firstName } = parsed as RememberedAccount;
      return { handle, firstName };
    }
  } catch {
    // fall through: a corrupt entry is forgotten
  }
  await store.remove(STORE_KEYS.account);
  return null;
}

export async function saveAccount(store: SecureStorePort, account: RememberedAccount) {
  await store.set(STORE_KEYS.account, JSON.stringify(account));
}

export async function forgetAccount(store: SecureStorePort) {
  await store.remove(STORE_KEYS.account);
}
