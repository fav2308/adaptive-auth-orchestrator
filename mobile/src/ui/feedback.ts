/**
 * Haptics (components.md §12, tokens `haptics`) and reduced motion. Haptics follow the OS
 * setting (expo-haptics does); a failure is silent, never an error on screen.
 */
import { useEffect, useState } from 'react';
import { AccessibilityInfo } from 'react-native';

import { playHaptic, type HapticKind } from './haptics';

export type { HapticKind };

export function haptic(kind: HapticKind): void {
  void Promise.resolve(playHaptic(kind)).catch(() => undefined);
}

/** "Reduce Motion" (iOS) / "Remove animations" (Android), live. */
export function useReducedMotion(): boolean {
  const [reduced, setReduced] = useState(false);
  useEffect(() => {
    let alive = true;
    AccessibilityInfo.isReduceMotionEnabled()
      .then((value) => alive && setReduced(value))
      .catch(() => undefined);
    const sub = AccessibilityInfo.addEventListener('reduceMotionChanged', setReduced);
    return () => {
      alive = false;
      sub.remove();
    };
  }, []);
  return reduced;
}
