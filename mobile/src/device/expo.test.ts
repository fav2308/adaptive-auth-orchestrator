import * as Crypto from 'expo-crypto';
import * as SecureStore from 'expo-secure-store';

import { expoCrypto, expoSecureStore } from './expo';

jest.mock('expo-crypto', () => ({
  CryptoDigestAlgorithm: { SHA256: 'SHA-256' },
  getRandomBytes: jest.fn((n: number) => new Uint8Array(n).fill(7)),
  randomUUID: jest.fn(() => '7d3f6c1a-2b4e-4f60-9a8b-0c1d2e3f4a5b'),
  digest: jest.fn(async () => new Uint8Array([1, 2, 3]).buffer),
}));

jest.mock('expo-secure-store', () => ({
  WHEN_UNLOCKED_THIS_DEVICE_ONLY: 'ThisDeviceOnly',
  getItemAsync: jest.fn(async () => 'v'),
  setItemAsync: jest.fn(async () => undefined),
  deleteItemAsync: jest.fn(async () => undefined),
}));

describe('Expo adapters', () => {
  it('crypto goes through expo-crypto', async () => {
    expect(expoCrypto.randomBytes(4)).toEqual(new Uint8Array([7, 7, 7, 7]));
    expect(expoCrypto.randomUUID()).toBe('7d3f6c1a-2b4e-4f60-9a8b-0c1d2e3f4a5b');
    await expect(expoCrypto.sha256(new Uint8Array([9]))).resolves.toEqual(
      new Uint8Array([1, 2, 3]),
    );
    expect(Crypto.digest).toHaveBeenCalledWith('SHA-256', new Uint8Array([9]));
  });

  it('secure store is this-device-only, on every call', async () => {
    const options = { keychainAccessible: 'ThisDeviceOnly' };
    await expect(expoSecureStore.get('k')).resolves.toBe('v');
    await expoSecureStore.set('k', 'x');
    await expoSecureStore.remove('k');
    expect(SecureStore.getItemAsync).toHaveBeenCalledWith('k', options);
    expect(SecureStore.setItemAsync).toHaveBeenCalledWith('k', 'x', options);
    expect(SecureStore.deleteItemAsync).toHaveBeenCalledWith('k', options);
  });
});
