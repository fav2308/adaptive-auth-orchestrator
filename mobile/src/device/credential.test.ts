import { MemoryStore, nodeCrypto } from '../test/fakes';
import {
  forgetAccount,
  loadAccount,
  loadOrCreateCredential,
  newDeviceSecret,
  saveAccount,
  secretDigest,
  STORE_KEYS,
} from './credential';
import { base64UrlDecode, base64UrlEncode, toHex } from './encoding';
import type { CryptoPort } from './ports';

// Known vector, computed independently (Python hashlib): bytes 0x00..0x1f.
const VECTOR_SECRET = 'AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8'; // gitleaks:allow (public SHA-256 test vector of bytes 0..31)
const VECTOR_SHA256 = '630dcd2966c4336691125448bbb25b4ff412a49c732db2c8abc1b8581bd710dd';
const ZERO_SECRET = 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA';
const ZERO_SHA256 = '66687aadf862bd776c8fc18b8e9f8e20089714856ee233b3902a591d0d5f2925';

const fixedCrypto = (
  bytes: Uint8Array,
  uuid = '7d3f6c1a-2b4e-4f60-9a8b-0c1d2e3f4a5b',
): CryptoPort => ({
  randomBytes: () => bytes,
  randomUUID: () => uuid,
  sha256: nodeCrypto.sha256,
});

describe('encoding', () => {
  it('base64url without padding, both ways', () => {
    const bytes = Uint8Array.from({ length: 32 }, (_, i) => i);
    expect(base64UrlEncode(bytes)).toBe(VECTOR_SECRET);
    expect(Array.from(base64UrlDecode(VECTOR_SECRET))).toEqual(Array.from(bytes));
    expect(base64UrlEncode(Uint8Array.from([0xfb, 0xff, 0xbf]))).toBe('-_-_');
    expect(base64UrlEncode(Uint8Array.from([0xff]))).toBe('_w');
    expect(base64UrlEncode(Uint8Array.from([0xff, 0xee]))).toBe('_-4');
    expect(Array.from(base64UrlDecode('_-4'))).toEqual([0xff, 0xee]);
  });

  it('refuses text that is not base64url', () => {
    expect(() => base64UrlDecode('a+b/')).toThrow('not base64url');
    expect(() => base64UrlDecode('abcde')).toThrow('not base64url');
  });

  it('hex is lowercase and zero-padded', () => {
    expect(toHex(Uint8Array.from([0, 15, 255]))).toBe('000fff');
  });
});

describe('device credential', () => {
  it('derives device_secret_sha256 from the raw 32 bytes (known vectors)', async () => {
    await expect(secretDigest(VECTOR_SECRET, nodeCrypto)).resolves.toBe(VECTOR_SHA256);
    await expect(secretDigest(ZERO_SECRET, nodeCrypto)).resolves.toBe(ZERO_SHA256);
  });

  it('refuses a secret that is not 32 bytes', async () => {
    await expect(secretDigest('AAAA', nodeCrypto)).rejects.toThrow('32 bytes');
  });

  it('a new secret is 32 random bytes in 43 base64url characters', () => {
    const secret = newDeviceSecret(nodeCrypto);
    expect(secret).toMatch(/^[A-Za-z0-9_-]{43}$/);
    expect(base64UrlDecode(secret)).toHaveLength(32);
    expect(() => newDeviceSecret(fixedCrypto(new Uint8Array(16)))).toThrow('wrong size');
  });

  it('creates install_id and device_secret on first launch and keeps them', async () => {
    const store = new MemoryStore();
    const bytes = Uint8Array.from({ length: 32 }, (_, i) => i);
    const first = await loadOrCreateCredential(store, fixedCrypto(bytes));
    expect(first).toEqual({
      installId: '7d3f6c1a-2b4e-4f60-9a8b-0c1d2e3f4a5b',
      deviceSecret: VECTOR_SECRET,
      deviceSecretSha256: VECTOR_SHA256,
    });
    expect(store.data.get(STORE_KEYS.installId)).toBe(first.installId);
    expect(store.data.get(STORE_KEYS.deviceSecret)).toBe(VECTOR_SECRET);
    // The digest is derived, never stored.
    expect([...store.data.values()]).not.toContain(VECTOR_SHA256);

    const again = await loadOrCreateCredential(store, nodeCrypto);
    expect(again).toEqual(first);
  });

  it('replaces a half-written or corrupt pair, and forgets the remembered account', async () => {
    const store = new MemoryStore();
    await store.set(STORE_KEYS.installId, 'not-a-uuid');
    await store.set(STORE_KEYS.deviceSecret, VECTOR_SECRET);
    await saveAccount(store, { handle: 'marina', firstName: 'Marina' });
    const credential = await loadOrCreateCredential(store, nodeCrypto);
    expect(credential.installId).toMatch(/^[0-9a-f-]{36}$/);
    expect(credential.deviceSecret).not.toBe(VECTOR_SECRET);
    await expect(loadAccount(store)).resolves.toBeNull();
  });
});

describe('remembered account', () => {
  it('round-trips and can be forgotten', async () => {
    const store = new MemoryStore();
    await expect(loadAccount(store)).resolves.toBeNull();
    await saveAccount(store, { handle: 'joao', firstName: 'João' });
    await expect(loadAccount(store)).resolves.toEqual({ handle: 'joao', firstName: 'João' });
    await forgetAccount(store);
    await expect(loadAccount(store)).resolves.toBeNull();
  });

  it('drops a corrupt entry', async () => {
    const store = new MemoryStore();
    await store.set(STORE_KEYS.account, '{not json');
    await expect(loadAccount(store)).resolves.toBeNull();
    await store.set(STORE_KEYS.account, JSON.stringify({ handle: 1 }));
    await expect(loadAccount(store)).resolves.toBeNull();
    expect(store.data.has(STORE_KEYS.account)).toBe(false);
  });
});
