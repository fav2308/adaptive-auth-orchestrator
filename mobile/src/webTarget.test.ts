/**
 * The web build's platform files (`*.web.ts`): a recording target only (mobile/README). Jest
 * runs as a phone, so these files are imported by name here.
 */
import * as Haptics from 'expo-haptics';

import { expoCrypto, expoSecureStore, memorySecureStore } from './device/expo.web';
import { expoSensors } from './signals/expoSensors.web';
import { unavailableSensors } from './signals/sensors';
import { playHaptic } from './ui/haptics.web';

jest.mock('expo-crypto', () => ({
  CryptoDigestAlgorithm: { SHA256: 'SHA-256' },
  getRandomBytes: jest.fn((n: number) => new Uint8Array(n).fill(7)),
  randomUUID: jest.fn(() => '7d3f6c1a-2b4e-4f60-9a8b-0c1d2e3f4a5b'),
  digest: jest.fn(async () => new Uint8Array([1, 2, 3]).buffer),
}));

describe('web target', () => {
  it('keeps the secure store in memory, one map per store', async () => {
    const store = memorySecureStore();
    expect(await store.get('install_id')).toBeNull();
    await store.set('install_id', 'abc');
    expect(await store.get('install_id')).toBe('abc');
    expect(await memorySecureStore().get('install_id')).toBeNull();
    await store.remove('install_id');
    expect(await store.get('install_id')).toBeNull();
    await expoSecureStore.set('k', 'v');
    expect(await expoSecureStore.get('k')).toBe('v');
  });

  it('uses expo-crypto for randomness and digests', async () => {
    expect(expoCrypto.randomBytes(4)).toEqual(new Uint8Array([7, 7, 7, 7]));
    expect(expoCrypto.randomUUID()).toBe('7d3f6c1a-2b4e-4f60-9a8b-0c1d2e3f4a5b');
    await expect(expoCrypto.sha256(new Uint8Array([9]))).resolves.toEqual(
      new Uint8Array([1, 2, 3]),
    );
  });

  it('reads no sensor: every section degrades', () => {
    expect(expoSensors).toBe(unavailableSensors);
  });

  it('plays no haptic', async () => {
    await expect(playHaptic('success')).resolves.toBeUndefined();
    expect(Haptics.notificationAsync).not.toHaveBeenCalled();
  });
});
