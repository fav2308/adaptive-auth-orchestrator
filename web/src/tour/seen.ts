/**
 * "Seen" flags in localStorage. Storage can be missing or refuse writes (private mode, a full
 * quota): then the tour simply opens again, which is harmless.
 */
export function hasSeen(key: string, storage: Storage | undefined = globalThis.localStorage): boolean {
  try {
    return storage?.getItem(key) === "seen";
  } catch {
    return false;
  }
}

export function markSeen(key: string, storage: Storage | undefined = globalThis.localStorage): void {
  try {
    storage?.setItem(key, "seen");
  } catch {
    // Not remembered: the tour opens again on the next visit.
  }
}
