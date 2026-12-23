/**
 * Ports for the phone's crypto and secure storage. The Expo adapters (expo-crypto,
 * expo-secure-store) are in `expo.ts`; tests use in-memory fakes, so every derivation is
 * tested headless.
 */
export interface CryptoPort {
  randomBytes(count: number): Uint8Array;
  randomUUID(): string;
  sha256(bytes: Uint8Array): Promise<Uint8Array>;
}

export interface SecureStorePort {
  get(key: string): Promise<string | null>;
  set(key: string, value: string): Promise<void>;
  remove(key: string): Promise<void>;
}
