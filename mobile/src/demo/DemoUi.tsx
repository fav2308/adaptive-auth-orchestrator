/**
 * The demo panel's own look (demo-panel.md): near-black, hazard yellow, JetBrains Mono, hazard
 * stripes. Same in light and dark, never the bank's tokens, never the Orla mark.
 */
import type { ReactNode } from 'react';
import { Pressable, Text as RNText, View, type PressableProps } from 'react-native';
import Svg, { Path } from 'react-native-svg';

import { demo, layout, radius, space, type as typeScale } from '../theme';

const mono = typeScale.mono!;

export function Mono({
  children,
  color = 'text',
  testID,
  live,
}: {
  children: ReactNode;
  color?: 'text' | 'muted' | 'accent' | 'danger' | 'onAccent';
  testID?: string;
  live?: boolean;
}) {
  return (
    <RNText
      testID={testID}
      maxFontSizeMultiplier={mono.maxFontSizeMultiplier}
      accessibilityLiveRegion={live ? 'polite' : undefined}
      style={{
        fontFamily: mono.fontFamily,
        fontSize: mono.fontSize,
        lineHeight: mono.lineHeight,
        color: demo[color],
      }}
    >
      {children}
    </RNText>
  );
}

/** Decorative hazard stripes (hidden from screen readers). */
export function Stripes({ width = 48, height = 28 }: { width?: number; height?: number }) {
  const step = 12;
  const paths: string[] = [];
  for (let x = -height; x < width + height; x += step) {
    paths.push(
      `M${x} ${height}L${x + height} 0L${x + height + step / 2} 0L${x + step / 2} ${height}Z`,
    );
  }
  return (
    <Svg
      width={width}
      height={height}
      accessible={false}
      importantForAccessibility="no-hide-descendants"
      style={{ backgroundColor: demo.stripeB }}
    >
      {paths.map((d) => (
        <Path key={d} d={d} fill={demo.stripeA} />
      ))}
    </Svg>
  );
}

export function DemoButton({
  label,
  primary = false,
  disabled,
  ...rest
}: Omit<PressableProps, 'children' | 'style'> & { label: string; primary?: boolean }) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityState={{ disabled: Boolean(disabled) }}
      disabled={disabled}
      style={({ pressed }) => ({
        minHeight: layout.hitTargetMin,
        minWidth: layout.hitTargetMin,
        paddingHorizontal: space[4],
        borderRadius: radius.xs,
        borderWidth: 1,
        borderColor: demo.accent,
        backgroundColor: primary || pressed ? demo.accent : 'transparent',
        alignItems: 'center',
        justifyContent: 'center',
        opacity: disabled ? 0.4 : 1,
      })}
      {...rest}
    >
      <Mono color={primary ? 'onAccent' : 'accent'}>{label}</Mono>
    </Pressable>
  );
}

export function Section({ title, children }: { title?: string; children: ReactNode }) {
  return (
    <View
      style={{
        borderTopWidth: 1,
        borderTopColor: demo.border,
        paddingTop: space[4],
        gap: space[3],
      }}
    >
      {title ? (
        <View accessible accessibilityRole="header">
          <Mono color="accent">{title.toUpperCase()}</Mono>
        </View>
      ) : null}
      {children}
    </View>
  );
}
