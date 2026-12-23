/**
 * HMAC-SHA256 (RFC 2104) over the phone's SHA-256 (expo-crypto through `CryptoPort`), and the
 * Wi-Fi hash of ADR-0052 §2: the first 16 lowercase hex characters of
 * HMAC-SHA256(install salt, SSID). The salt is per install (q10) and never leaves the phone;
 * the SSID is hashed here and dropped.
 */
import { toHex } from '../device/encoding';
import type { CryptoPort } from '../device/ports';

const BLOCK = 64;

/** UTF-8 bytes of a string (no TextEncoder dependency). */
export function utf8(text: string): Uint8Array {
  const out: number[] = [];
  for (const char of text) {
    const code = char.codePointAt(0)!;
    if (code < 0x80) out.push(code);
    else if (code < 0x800) out.push(0xc0 | (code >> 6), 0x80 | (code & 0x3f));
    else if (code < 0x10000)
      out.push(0xe0 | (code >> 12), 0x80 | ((code >> 6) & 0x3f), 0x80 | (code & 0x3f));
    else
      out.push(
        0xf0 | (code >> 18),
        0x80 | ((code >> 12) & 0x3f),
        0x80 | ((code >> 6) & 0x3f),
        0x80 | (code & 0x3f),
      );
  }
  return new Uint8Array(out);
}

function concat(a: Uint8Array, b: Uint8Array): Uint8Array {
  const out = new Uint8Array(a.length + b.length);
  out.set(a, 0);
  out.set(b, a.length);
  return out;
}

export async function hmacSha256(
  key: Uint8Array,
  message: Uint8Array,
  crypto: CryptoPort,
): Promise<Uint8Array> {
  let k = key.length > BLOCK ? await crypto.sha256(key) : key;
  const padded = new Uint8Array(BLOCK);
  padded.set(k, 0);
  k = padded;
  const inner = new Uint8Array(BLOCK);
  const outer = new Uint8Array(BLOCK);
  for (let i = 0; i < BLOCK; i++) {
    inner[i] = k[i]! ^ 0x36;
    outer[i] = k[i]! ^ 0x5c;
  }
  const innerHash = await crypto.sha256(concat(inner, message));
  return crypto.sha256(concat(outer, innerHash));
}

export const WIFI_HASH_PATTERN = /^[0-9a-f]{16}$/;

/** `network.wifi_hash`: 16 lowercase hex of HMAC-SHA256(salt, SSID). */
export async function wifiHash(
  salt: Uint8Array,
  ssid: string,
  crypto: CryptoPort,
): Promise<string> {
  return toHex(await hmacSha256(salt, utf8(ssid), crypto)).slice(0, 16);
}
