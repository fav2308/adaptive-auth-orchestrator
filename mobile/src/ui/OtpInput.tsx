import { useRef, type ComponentRef } from 'react';
import { Pressable, TextInput, View } from 'react-native';

import { useI18n } from '../i18n/I18nProvider';
import { layout, radius, space, type as typeScale, useTheme } from '../theme';
import { Text } from './Text';

export interface OtpInputProps {
  value: string;
  onChange: (value: string) => void;
  length?: number;
  disabled?: boolean;
  error?: boolean;
}

/**
 * components.md §2.4: six boxes drawn over one real field, so screen readers see one input
 * ("Código de 6 dígitos"), paste fills every box and iOS one-time-code autofill works.
 */
export function OtpInput({
  value,
  onChange,
  length = 6,
  disabled = false,
  error = false,
}: OtpInputProps) {
  const { colors } = useTheme();
  const { t } = useI18n();
  const input = useRef<ComponentRef<typeof TextInput>>(null);
  const otp = typeScale.otp!;
  return (
    <Pressable
      onPress={() => input.current?.focus()}
      accessible={false}
      style={{ alignSelf: 'stretch' }}
    >
      <View style={{ flexDirection: 'row', justifyContent: 'center', gap: space[3] }}>
        {Array.from({ length }, (_, i) => (
          <View
            key={i}
            importantForAccessibility="no-hide-descendants"
            accessibilityElementsHidden
            style={{
              width: layout.hitTargetMin,
              height: layout.inputHeight,
              borderRadius: radius.sm,
              borderWidth: error ? 2 : 1,
              borderColor: error ? colors.danger : colors.borderStrong,
              backgroundColor: colors.surface,
              alignItems: 'center',
              justifyContent: 'center',
              opacity: disabled ? 0.4 : 1,
            }}
          >
            <Text variant="otp" color="text">
              {value[i] ?? ''}
            </Text>
          </View>
        ))}
      </View>
      <TextInput
        ref={input}
        value={value}
        onChangeText={(text) => onChange(text.replace(/\D/g, '').slice(0, length))}
        editable={!disabled}
        keyboardType="number-pad"
        textContentType="oneTimeCode"
        autoComplete="one-time-code"
        maxLength={length}
        accessibilityLabel={t('a11y.chal.otp.field')}
        caretHidden
        style={{
          position: 'absolute',
          left: 0,
          right: 0,
          top: 0,
          bottom: 0,
          opacity: 0.02,
          color: 'transparent',
          fontFamily: otp.fontFamily,
        }}
        testID="otp-input"
      />
    </Pressable>
  );
}
