import { ActivityIndicator, Pressable, View, type PressableProps } from 'react-native';

import { useI18n } from '../i18n/I18nProvider';
import { layout, radius, space, useTheme } from '../theme';
import { Text } from './Text';

export type ButtonVariant = 'primary' | 'secondary' | 'tertiary' | 'destructive';

export interface ButtonProps extends Omit<PressableProps, 'children' | 'style'> {
  label: string;
  variant?: ButtonVariant;
  loading?: boolean;
  hint?: string;
}

/** components.md §1. Loading keeps the width and tells screen readers to wait. */
export function Button({
  label,
  variant = 'primary',
  loading = false,
  disabled,
  hint,
  ...rest
}: ButtonProps) {
  const { colors } = useTheme();
  const { t } = useI18n();
  const inactive = Boolean(disabled) || loading;
  const fill = {
    primary: colors.accentStrong,
    secondary: colors.accentBg,
    tertiary: 'transparent',
    destructive: colors.dangerStrong,
  }[variant];
  const pressedFill = {
    primary: colors.accentPressed,
    secondary: colors.accentBg,
    tertiary: colors.surface2,
    destructive: colors.dangerStrong,
  }[variant];
  const labelColor = (
    {
      primary: 'onAccent',
      secondary: 'accent',
      tertiary: 'accent',
      destructive: 'onDanger',
    } as const
  )[variant];
  const height = variant === 'tertiary' ? layout.hitTargetMin : layout.buttonHeight;
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={loading ? `${label}. ${t('a11y.common.button_loading')}` : label}
      accessibilityHint={hint}
      accessibilityState={{ disabled: inactive, busy: loading }}
      disabled={inactive}
      style={({ pressed }) => ({
        minHeight: height,
        borderRadius: radius.md,
        backgroundColor: pressed ? pressedFill : fill,
        alignItems: 'center',
        justifyContent: 'center',
        paddingHorizontal: space[5],
        paddingVertical: space[3],
        opacity: disabled && !loading ? 0.4 : 1,
      })}
      {...rest}
    >
      <View>
        {loading ? (
          <ActivityIndicator color={colors[labelColor]} />
        ) : (
          <Text variant="label" color={labelColor} align="center">
            {label}
          </Text>
        )}
      </View>
    </Pressable>
  );
}
