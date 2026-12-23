import * as Crypto from 'expo-crypto';
import * as SecureStore from 'expo-secure-store';

import type { CryptoPort, SecureStorePort } from './ports';

export const expoCrypto: CryptoPort = {
  randomBytes: (count) => Crypto.getRandomBytes(count),
  randomUUID: () => Crypto.randomUUID(),
  async sha256(bytes) {
    const digest = await Crypto.digest(Crypto.CryptoDigestAlgorithm.SHA256, new Uint8Array(bytes));
    return new Uint8Array(digest);
  },
};

const OPTIONS: SecureStore.SecureStoreOptions = {
  keychainAccessible: SecureStore.WHEN_UNLOCKED_THIS_DEVICE_ONLY,
};

/** Keychain (iOS) / Keystore-encrypted prefs (Android), this device only. */
export const expoSecureStore: SecureStorePort = {
  get: (key) => SecureStore.getItemAsync(key, OPTIONS),
  set: (key, value) => SecureStore.setItemAsync(key, value, OPTIONS),
  remove: (key) => SecureStore.deleteItemAsync(key, OPTIONS),
};
