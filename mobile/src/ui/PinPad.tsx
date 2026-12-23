import { useState } from 'react';
import { Pressable, View } from 'react-native';

import { useI18n } from '../i18n/I18nProvider';
import { layout, radius, space, useTheme } from '../theme';
import { Text } from './Text';

const KEYS = ['1', '2', '3', '4', '5', '6', '7', '8', '9', '', '0', 'del'] as const;

export interface PinPadProps {
  length?: number;
  disabled?: boolean;
  /** Called once with the full PIN. To clear the pad, remount it with a new React `key`. */
  onComplete: (pin: string) => void;
}

/**
 * components.md §2.5: dots + a fixed numeric pad (no shuffling). The PIN lives only in this
 * component's state and is handed to `onComplete`; it is never stored or logged.
 */
export function PinPad({ length = 4, disabled = false, onComplete }: PinPadProps) {
  const { colors } = useTheme();
  const { t } = useI18n();
  const [pin, setPin] = useState('');

  const press = (key: (typeof KEYS)[number]) => {
    if (disabled) return;
    if (key === 'del') {
      setPin((p) => p.slice(0, -1));
      return;
    }
    if (pin.length >= length) return;
    const next = pin + key;
    setPin(next);
    if (next.length === length) onComplete(next);
  };

  return (
    <View style={{ gap: space[6], alignItems: 'center' }}>
      <View
        accessible
        accessibilityLabel={t('a11y.chal.password.dots', { n: pin.length })}
        accessibilityLiveRegion="polite"
        style={{ flexDirection: 'row', gap: space[5] }}
        testID="pin-dots"
      >
        {Array.from({ length }, (_, i) => (
          <View
            key={i}
            style={{
              width: space[4],
              height: space[4],
              borderRadius: radius.pill,
              borderWidth: 2,
              borderColor: colors.borderStrong,
              backgroundColor: i < pin.length ? colors.text : 'transparent',
            }}
          />
        ))}
      </View>
      <View
        style={{
          flexDirection: 'row',
          flexWrap: 'wrap',
          width: (layout.hitTargetMin + space[7]) * 3,
          justifyContent: 'center',
        }}
      >
        {KEYS.map((key, i) =>
          key === '' ? (
            <View key={`blank-${i}`} style={{ width: layout.hitTargetMin + space[7] }} />
          ) : (
            <Pressable
              key={key}
              accessibilityRole="button"
              accessibilityLabel={key === 'del' ? t('a11y.common.pad_delete') : key}
              accessibilityState={{ disabled }}
              disabled={disabled}
              onPress={() => press(key)}
              style={({ pressed }) => ({
                width: layout.hitTargetMin + space[7],
                minHeight: layout.buttonHeight + space[2],
                alignItems: 'center',
                justifyContent: 'center',
                borderRadius: radius.md,
                backgroundColor: pressed ? colors.surface2 : 'transparent',
                opacity: disabled ? 0.4 : 1,
              })}
            >
              <Text variant={key === 'del' ? 'label' : 'title2'} color="text">
                {key === 'del' ? '⌫' : key}
              </Text>
            </Pressable>
          ),
        )}
      </View>
    </View>
  );
}
