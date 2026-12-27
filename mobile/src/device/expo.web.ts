/**
 * Web build only (a recording target, not a product; mobile/README). Metro picks this file
 * for `--platform web`; the phone bundle uses `expo.ts` (Keychain / Keystore).
 *
 * A browser has no secure store, so the device credential and the Wi-Fi salt live in memory:
 * a reload is a new install. Nothing is written to localStorage or cookies.
 */
import * as Crypto from 'expo-crypto';

import type { CryptoPort, SecureStorePort } from './ports';

export const expoCrypto: CryptoPort = {
  randomBytes: (count) => Crypto.getRandomBytes(count),
  randomUUID: () => Crypto.randomUUID(),
  async sha256(bytes) {
    const digest = await Crypto.digest(Crypto.CryptoDigestAlgorithm.SHA256, new Uint8Array(bytes));
    return new Uint8Array(digest);
  },
};

/** One in-memory map per page load. */
export function memorySecureStore(): SecureStorePort {
  const values = new Map<string, string>();
  return {
    get: async (key) => values.get(key) ?? null,
    set: async (key, value) => {
      values.set(key, value);
    },
    remove: async (key) => {
      values.delete(key);
    },
  };
}

export const expoSecureStore: SecureStorePort = memorySecureStore();
