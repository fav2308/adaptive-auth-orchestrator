import { createHash, randomBytes, randomUUID } from 'node:crypto';

import type { CryptoPort, SecureStorePort } from '../device/ports';

export class MemoryStore implements SecureStorePort {
  readonly data = new Map<string, string>();
  async get(key: string) {
    return this.data.get(key) ?? null;
  }
  async set(key: string, value: string) {
    this.data.set(key, value);
  }
  async remove(key: string) {
    this.data.delete(key);
  }
}

/** node:crypto behind the same port as expo-crypto. */
export const nodeCrypto: CryptoPort = {
  randomBytes: (n) => new Uint8Array(randomBytes(n)),
  randomUUID: () => randomUUID(),
  sha256: async (bytes) => new Uint8Array(createHash('sha256').update(bytes).digest()),
};

/** A deterministic UUIDv4 sequence for asserting keys. */
export function uuidSequence(prefix = '00000000-0000-4000-8000-') {
  let n = 0;
  return () => `${prefix}${String(++n).padStart(12, '0')}`;
}

export interface Recorded {
  url: string;
  method: string;
  headers: Record<string, string>;
  body: string | undefined;
}

type Reply = { status: number; body?: unknown } | Error;

/** A fetch that answers from a queue and records every request. */
export function scriptedFetch(replies: Reply[]) {
  const calls: Recorded[] = [];
  const impl = (async (input: RequestInfo | URL, init?: RequestInit) => {
    calls.push({
      url: String(input),
      method: init?.method ?? 'GET',
      headers: { ...(init?.headers as Record<string, string>) },
      body: init?.body as string | undefined,
    });
    const reply = replies.shift();
    if (!reply) throw new Error('no scripted reply left');
    if (reply instanceof Error) throw reply;
    const text = reply.body === undefined ? '' : JSON.stringify(reply.body);
    return new Response(reply.status === 204 ? null : text, {
      status: reply.status,
      headers: { 'Content-Type': 'application/json' },
    });
  }) as typeof fetch;
  return { impl, calls };
}

/**
 * An install that already went through ONB-02 and the ONB-11/12 explainers, so a flow test
 * starts where it did before 5.6 (welcome, unlock) and lands on Home after login.
 */
export async function seedOnboarded(store: SecureStorePort) {
  await store.set('orla.consent.privacy', '1');
  await store.set('orla.explainer.location', '1');
  await store.set('orla.explainer.rhythm', '1');
}
