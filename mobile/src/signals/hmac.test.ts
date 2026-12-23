import { createHmac } from 'node:crypto';

import { toHex } from '../device/encoding';
import { nodeCrypto } from '../test/fakes';
import { hmacSha256, utf8, wifiHash, WIFI_HASH_PATTERN } from './hmac';

const bytes = (text: string) => new Uint8Array(Buffer.from(text, 'utf8'));

describe('HMAC-SHA256 and the Wi-Fi hash', () => {
  it('matches RFC 4231 test case 2', async () => {
    const mac = await hmacSha256(bytes('Jefe'), bytes('what do ya want for nothing?'), nodeCrypto);
    expect(toHex(mac)).toBe('5bdcc146bf60754e6a042426089575c75a003f089d2739839dec58b964ec3843');
  });

  it('matches RFC 4231 test case 6 (a key longer than the block)', async () => {
    const key = new Uint8Array(131).fill(0xaa);
    const mac = await hmacSha256(
      key,
      bytes('Test Using Larger Than Block-Size Key - Hash Key First'),
      nodeCrypto,
    );
    expect(toHex(mac)).toBe('60e431591ee0b67f0d8a26aacbf5b77f8e0bc6213728c5140546040f0ee37f54');
  });

  it('encodes UTF-8 like Node does', () => {
    for (const text of ['Orla', 'Café da Esquina', 'Wi-Fi 🚀 Casa', 'ĀĒ', '']) {
      expect(Array.from(utf8(text))).toEqual(Array.from(Buffer.from(text, 'utf8')));
    }
  });

  it('wifi_hash is the first 16 hex of HMAC-SHA256(salt, SSID) (known vector)', async () => {
    const salt = Uint8Array.from({ length: 32 }, (_, i) => i + 1);
    const hash = await wifiHash(salt, 'Orla-Demo-5G', nodeCrypto);
    const expected = createHmac('sha256', Buffer.from(salt))
      .update('Orla-Demo-5G')
      .digest('hex')
      .slice(0, 16);
    expect(hash).toBe(expected);
    expect(hash).toBe('f7998b8d0b280b95');
    expect(hash).toMatch(WIFI_HASH_PATTERN);
  });

  it('the same network hashes differently on another install (per-install salt)', async () => {
    const a = await wifiHash(new Uint8Array(32).fill(1), 'Casa', nodeCrypto);
    const b = await wifiHash(new Uint8Array(32).fill(2), 'Casa', nodeCrypto);
    expect(a).not.toBe(b);
    expect(a).not.toContain('Casa');
  });
});
