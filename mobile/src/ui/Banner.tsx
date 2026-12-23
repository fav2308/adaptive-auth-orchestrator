import { View } from 'react-native';

import { radius, space, useTheme, type ColorTokens } from '../theme';
import { Text } from './Text';

export type BannerVariant = 'info' | 'warning' | 'danger' | 'ok' | 'offline';

const TOKENS: Record<BannerVariant, [keyof ColorTokens, keyof ColorTokens, keyof ColorTokens]> = {
  info: ['accentBg', 'accentBorder', 'accent'],
  warning: ['warningBg', 'warningBorder', 'warning'],
  danger: ['dangerBg', 'dangerBorder', 'danger'],
  ok: ['okBg', 'okBorder', 'ok'],
  offline: ['surface2', 'border', 'text2'],
};

export interface BannerProps {
  variant: BannerVariant;
  title: string;
  body?: string;
  /** Errors that appear after an action are alerts; anything else is a polite live region. */
  alert?: boolean;
  testID?: string;
}

/** components.md §7: inline, at the top of the content, never floating. */
export function Banner({ variant, title, body, alert = false, testID }: BannerProps) {
  const { colors } = useTheme();
  const [bg, border, fg] = TOKENS[variant];
  return (
    <View
      testID={testID}
      accessible
      accessibilityRole={alert ? 'alert' : 'text'}
      accessibilityLiveRegion={alert ? 'assertive' : 'polite'}
      style={{
        backgroundColor: colors[bg],
        borderColor: colors[border],
        borderWidth: 1,
        borderRadius: radius.sm,
        padding: space[4],
        gap: space[2],
      }}
    >
      <Text variant="bodyStrong" color={fg}>
        {title}
      </Text>
      {body ? (
        <Text variant="callout" color={variant === 'offline' ? 'text2' : fg}>
          {body}
        </Text>
      ) : null}
    </View>
  );
}
