import type { ReactNode } from 'react';
import { Text as RNText, View } from 'react-native';

import { demo, radius, space, type as typeScale } from '../theme';

/**
 * A demo-styled block (demo-panel.md: near-black, hazard yellow, mono, same in both themes).
 * Used for what only exists in the simulation, such as the demo OTP code (Q-A4): it must
 * never look like a bank screen.
 */
export function DemoNote({ children, testID }: { children: ReactNode; testID?: string }) {
  return (
    <View
      testID={testID}
      style={{
        backgroundColor: demo.bg,
        borderColor: demo.accent,
        borderWidth: 2,
        borderRadius: radius.sm,
        padding: space[4],
        gap: space[3],
      }}
    >
      {children}
    </View>
  );
}

export function DemoText({ children, muted = false }: { children: ReactNode; muted?: boolean }) {
  const mono = typeScale.mono!;
  return (
    <RNText
      maxFontSizeMultiplier={mono.maxFontSizeMultiplier}
      style={{
        fontFamily: mono.fontFamily,
        fontSize: mono.fontSize,
        lineHeight: mono.lineHeight,
        color: muted ? demo.muted : demo.accent,
      }}
    >
      {children}
    </RNText>
  );
}
