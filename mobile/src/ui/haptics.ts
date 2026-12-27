/** The native haptics (expo-haptics). On web, `haptics.web.ts` replaces this file. */
import * as Haptics from 'expo-haptics';

export type HapticKind = 'selection' | 'confirm' | 'success' | 'warning' | 'error';

export function playHaptic(kind: HapticKind): Promise<void> {
  switch (kind) {
    case 'selection':
      return Haptics.selectionAsync();
    case 'confirm':
      return Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Medium);
    case 'success':
      return Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success);
    case 'warning':
      return Haptics.notificationAsync(Haptics.NotificationFeedbackType.Warning);
    case 'error':
      return Haptics.notificationAsync(Haptics.NotificationFeedbackType.Error);
  }
}
