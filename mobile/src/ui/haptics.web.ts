/**
 * Web build only (a recording target, not a product; mobile/README): no haptics at all.
 * Metro picks this file for `--platform web`; the phone bundle uses `haptics.ts`.
 */
import type { HapticKind } from './haptics';

export type { HapticKind };

export function playHaptic(_kind: HapticKind): Promise<void> {
  return Promise.resolve();
}
