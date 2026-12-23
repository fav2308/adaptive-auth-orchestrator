import { Text as RNText, type TextProps, type TextStyle } from 'react-native';

import { type ColorTokens, type as typeScale, useTheme } from '../theme';

export type TextVariant = keyof typeof typeScale;

export interface AppTextProps extends TextProps {
  variant?: TextVariant;
  color?: keyof ColorTokens;
  align?: TextStyle['textAlign'];
}

/** Text with a type token: font, size, line height and its font-scaling cap. */
export function Text({ variant = 'body', color = 'text', align, style, ...rest }: AppTextProps) {
  const { colors } = useTheme();
  const t = typeScale[variant] ?? typeScale.body!;
  return (
    <RNText
      maxFontSizeMultiplier={t.maxFontSizeMultiplier}
      style={[
        {
          fontFamily: t.fontFamily,
          fontSize: t.fontSize,
          lineHeight: t.lineHeight,
          letterSpacing: t.letterSpacing,
          fontVariant: t.fontVariant,
          color: colors[color],
          textAlign: align,
        },
        style,
      ]}
      {...rest}
    />
  );
}
