/**
 * `AmountInput` (components.md §2.2): cents first ("125000" reads R$ 1.250,00), an in-app pad
 * so cadence capture and layout are the same on iOS and Android, and a real text field under
 * it for a hardware keyboard, a screen reader that prefers the system keyboard, and paste.
 *
 * The value is a string of digits (cents), never a float. Typing cadence (`typing.*`,
 * `field = pix_amount`) sees only when the number of digits changes, never which digit.
 */
import { Pressable, TextInput, View } from 'react-native';

import { formatBRL } from '../format/money';
import { useI18n } from '../i18n/I18nProvider';
import type { CadenceCapture } from '../signals/SignalsContext';
import { fontFamily, layout, radius, space, type as typeScale, useTheme } from '../theme';
import { haptic } from './feedback';
import { Text } from './Text';

/** Up to R$ 9.999.999,99: more than any balance or limit here. */
export const MAX_AMOUNT_DIGITS = 9;

const KEYS = ['1', '2', '3', '4', '5', '6', '7', '8', '9', '', '0', 'del'] as const;

/** Digits without leading zeros, capped. */
export function normalizeDigits(digits: string): string {
  return digits.replace(/\D/g, '').replace(/^0+/, '').slice(0, MAX_AMOUNT_DIGITS);
}

/** The wire amount ("1250.00") of a digit string ("125000"). */
export function digitsToMoney(digits: string): string {
  const padded = normalizeDigits(digits).padStart(3, '0');
  return `${padded.slice(0, -2)}.${padded.slice(-2)}`;
}

/**
 * A pasted amount ("1.250,00", "R$ 50", "12.5") as cents digits: the last "," or "." followed
 * by one or two digits is the decimal mark, other marks group thousands; no decimal mark means
 * whole reais. Null when it has no digits or is above the maximum (refused, never cut short).
 */
export function parsePastedAmount(text: string): string | null {
  const clean = text.replace(/[^\d.,]/g, '');
  if (!/\d/.test(clean)) return null;
  const decimal = /[.,](\d{1,2})$/.exec(clean);
  const raw = decimal
    ? `${clean.slice(0, decimal.index).replace(/\D/g, '')}${decimal[1]!.padEnd(2, '0')}`
    : `${clean.replace(/\D/g, '')}00`;
  const digits = raw.replace(/^0+/, '');
  return digits.length > MAX_AMOUNT_DIGITS ? null : digits;
}

export interface AmountInputProps {
  digits: string;
  onChange: (digits: string) => void;
  capture: CadenceCapture;
  disabled?: boolean;
  testID?: string;
}

export function AmountInput({ digits, onChange, capture, disabled, testID }: AmountInputProps) {
  const { colors } = useTheme();
  const { t, locale } = useI18n();
  const shown = formatBRL(digitsToMoney(digits), locale);

  const set = (next: string) => {
    const normalized = normalizeDigits(next);
    if (normalized === digits) return;
    capture.change(digits.length, normalized.length);
    onChange(normalized);
  };

  const press = (key: (typeof KEYS)[number]) => {
    haptic('selection');
    if (key === 'del') set(digits.slice(0, -1));
    else if (digits.length < MAX_AMOUNT_DIGITS) set(digits + key);
  };

  const onChangeText = (text: string) => {
    // More than one character at once is a paste: it replaces the amount (read as reais),
    // never merges with it; an amount above the maximum is refused (QA 5.7 m1, m2).
    if (text.length - shown.length > 1) {
      const inserted = text.includes(shown) ? text.replace(shown, '') : text;
      const pasted = parsePastedAmount(inserted);
      if (pasted === null) {
        haptic('error');
        return;
      }
      set(pasted);
      return;
    }
    set(normalizeDigits(text));
  };

  const amountType = typeScale.amountXL!;
  return (
    <View style={{ gap: space[4] }} testID={testID}>
      <TextInput
        value={shown}
        onChangeText={onChangeText}
        editable={!disabled}
        keyboardType="number-pad"
        showSoftInputOnFocus={false}
        contextMenuHidden={false}
        accessibilityLabel={t('a11y.pix.amount_value', { amount: shown })}
        accessibilityLiveRegion="polite"
        testID="amount-field"
        maxFontSizeMultiplier={amountType.maxFontSizeMultiplier}
        style={{
          fontFamily: fontFamily.semibold,
          fontSize: amountType.fontSize,
          lineHeight: amountType.lineHeight,
          letterSpacing: amountType.letterSpacing,
          color: colors.text,
          textAlign: 'center',
          minHeight: layout.inputHeight,
          fontVariant: ['tabular-nums'],
        }}
      />
      <View
        style={{
          flexDirection: 'row',
          flexWrap: 'wrap',
          alignSelf: 'center',
          width: (layout.hitTargetMin + space[8]) * 3,
        }}
      >
        {KEYS.map((key, i) =>
          key === '' ? (
            <View key={`blank-${i}`} style={{ width: layout.hitTargetMin + space[8] }} />
          ) : (
            <Pressable
              key={key}
              accessibilityRole="button"
              accessibilityLabel={key === 'del' ? t('a11y.common.pad_delete') : key}
              accessibilityState={{ disabled: Boolean(disabled) }}
              disabled={disabled}
              onPress={() => press(key)}
              testID={`amount-key-${key}`}
              style={({ pressed }) => ({
                width: layout.hitTargetMin + space[8],
                minHeight: layout.buttonHeight,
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
