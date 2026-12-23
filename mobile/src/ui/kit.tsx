/**
 * Small shared pieces of the working screens (components.md §3, §4, §7, §8): a card, the
 * status pill, a list row, a section header and a skeleton block. Tokens only.
 */
import type { ReactNode } from 'react';
import { Pressable, View, type ViewStyle } from 'react-native';

import { useI18n } from '../i18n/I18nProvider';
import { layout, radius, space, useTheme, type ColorTokens } from '../theme';
import { Icon, type IconName } from './Icon';
import { Text } from './Text';

export function Card({
  children,
  testID,
  style,
}: {
  children: ReactNode;
  testID?: string;
  style?: ViewStyle;
}) {
  const { colors } = useTheme();
  return (
    <View
      testID={testID}
      style={[
        {
          backgroundColor: colors.surface,
          borderColor: colors.border,
          borderWidth: 1,
          borderRadius: radius.md,
          padding: layout.cardPadding,
          gap: space[3],
        },
        style,
      ]}
    >
      {children}
    </View>
  );
}

export type PillVariant = 'warning' | 'ok' | 'danger' | 'neutral' | 'info';

const PILL: Record<PillVariant, [keyof ColorTokens, keyof ColorTokens, keyof ColorTokens]> = {
  warning: ['warningBg', 'warningBorder', 'warning'],
  ok: ['okBg', 'okBorder', 'ok'],
  danger: ['dangerBg', 'dangerBorder', 'danger'],
  neutral: ['surface2', 'border', 'text2'],
  info: ['accentBg', 'accentBorder', 'accent'],
};

/** `StatusPill`: a dot and a word, never colour alone. */
export function Pill({ label, variant = 'neutral' }: { label: string; variant?: PillVariant }) {
  const { colors } = useTheme();
  const [bg, border, fg] = PILL[variant];
  return (
    <View
      style={{
        alignSelf: 'flex-start',
        flexDirection: 'row',
        alignItems: 'center',
        gap: space[2],
        paddingHorizontal: space[3],
        paddingVertical: space[1],
        borderRadius: radius.pill,
        borderWidth: 1,
        borderColor: colors[border],
        backgroundColor: colors[bg],
      }}
    >
      <View
        style={{
          width: space[3],
          height: space[3],
          borderRadius: radius.pill,
          backgroundColor: colors[fg],
        }}
      />
      <Text variant="caption" color={fg}>
        {label}
      </Text>
    </View>
  );
}

/** The "Em breve" pill of every showcase action (showcase.md). */
export function SoonPill() {
  const { t } = useI18n();
  return <Pill label={t('show.pill')} />;
}

export interface ListRowProps {
  title: string;
  subtitle?: string;
  icon?: IconName;
  /** Trailing text (a count, a state) or a node (an amount, a pill). */
  trailing?: ReactNode;
  onPress?: () => void;
  /** One focusable element with a combined label (components.md §13). */
  accessibilityLabel?: string;
  testID?: string;
  disabled?: boolean;
}

/** `ListItem`: 64 pt rows; a navigation row has a chevron. */
export function ListRow({
  title,
  subtitle,
  icon,
  trailing,
  onPress,
  accessibilityLabel,
  testID,
  disabled,
}: ListRowProps) {
  const { colors } = useTheme();
  const body = (
    <>
      {icon ? <Icon name={icon} /> : null}
      <View style={{ flex: 1, gap: space[1] }}>
        <Text variant="bodyStrong">{title}</Text>
        {subtitle ? (
          <Text variant="footnote" color="muted">
            {subtitle}
          </Text>
        ) : null}
      </View>
      {typeof trailing === 'string' ? (
        <Text variant="callout" color="text2">
          {trailing}
        </Text>
      ) : (
        trailing
      )}
      {onPress ? <Icon name="chevron" color="muted" size={layout.iconSize.md} /> : null}
    </>
  );
  const style = {
    minHeight: layout.listItemMinHeight,
    flexDirection: 'row' as const,
    alignItems: 'center' as const,
    gap: space[4],
    paddingVertical: space[3],
  };
  if (!onPress) {
    return (
      <View
        style={style}
        testID={testID}
        accessible
        accessibilityLabel={accessibilityLabel ?? [title, subtitle].filter(Boolean).join(', ')}
      >
        {body}
      </View>
    );
  }
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={accessibilityLabel ?? [title, subtitle].filter(Boolean).join(', ')}
      accessibilityState={{ disabled: Boolean(disabled) }}
      disabled={disabled}
      onPress={onPress}
      testID={testID}
      style={({ pressed }) => ({
        ...style,
        borderRadius: radius.sm,
        backgroundColor: pressed ? colors.surface2 : 'transparent',
        opacity: disabled ? 0.4 : 1,
      })}
    >
      {body}
    </Pressable>
  );
}

export function SectionTitle({ children }: { children: string }) {
  return (
    <Text variant="overline" color="muted" accessibilityRole="header">
      {children.toUpperCase()}
    </Text>
  );
}

/** A static skeleton block (the shimmer is decorative); the container says "Carregando". */
export function Skeleton({
  height = space[6],
  width = '100%',
}: {
  height?: number;
  width?: ViewStyle['width'];
}) {
  const { colors } = useTheme();
  return (
    <View
      style={{ height, width, borderRadius: radius.sm, backgroundColor: colors.skeleton }}
      accessible={false}
    />
  );
}

export function Loading({ rows = 3, testID }: { rows?: number; testID?: string }) {
  const { t } = useI18n();
  return (
    <View
      accessible
      accessibilityLabel={t('a11y.common.loading')}
      style={{ gap: space[3] }}
      testID={testID ?? 'loading'}
    >
      {Array.from({ length: rows }, (_, i) => (
        <Skeleton key={i} height={layout.listItemMinHeight - space[4]} />
      ))}
    </View>
  );
}

/** A close (✕) button at the top of a final screen or a flow. */
export function CloseButton({ onPress, disabled }: { onPress: () => void; disabled?: boolean }) {
  const { t } = useI18n();
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={t('a11y.common.close')}
      onPress={onPress}
      disabled={disabled}
      hitSlop={space[3]}
      style={{
        minWidth: layout.hitTargetMin,
        minHeight: layout.hitTargetMin,
        justifyContent: 'center',
      }}
    >
      <Icon name="close" color="text" />
    </Pressable>
  );
}

/** A back chevron for a pushed screen (iOS swipe-back and Android back work too). */
export function BackButton({ onPress }: { onPress: () => void }) {
  const { t } = useI18n();
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={t('a11y.common.back')}
      onPress={onPress}
      hitSlop={space[3]}
      style={{
        minWidth: layout.hitTargetMin,
        minHeight: layout.hitTargetMin,
        justifyContent: 'center',
        transform: [{ scaleX: -1 }],
        alignSelf: 'flex-start',
      }}
    >
      <Icon name="chevron" color="text" />
    </Pressable>
  );
}
