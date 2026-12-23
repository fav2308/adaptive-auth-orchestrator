/**
 * Haptics (components.md §12, tokens `haptics`) and reduced motion. Haptics follow the OS
 * setting (expo-haptics does); a failure is silent, never an error on screen.
 */
import * as Haptics from 'expo-haptics';
import { useEffect, useState } from 'react';
import { AccessibilityInfo } from 'react-native';

export type HapticKind = 'selection' | 'confirm' | 'success' | 'warning' | 'error';

export function haptic(kind: HapticKind): void {
  let run: Promise<void>;
  switch (kind) {
    case 'selection':
      run = Haptics.selectionAsync();
      break;
    case 'confirm':
      run = Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Medium);
      break;
    case 'success':
      run = Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success);
      break;
    case 'warning':
      run = Haptics.notificationAsync(Haptics.NotificationFeedbackType.Warning);
      break;
    case 'error':
      run = Haptics.notificationAsync(Haptics.NotificationFeedbackType.Error);
      break;
  }
  void Promise.resolve(run).catch(() => undefined);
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
