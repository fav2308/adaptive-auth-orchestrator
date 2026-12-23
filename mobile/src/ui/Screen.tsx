import type { ReactNode } from 'react';
import { ScrollView, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { layout, space, useTheme } from '../theme';

export interface ScreenProps {
  children: ReactNode;
  /** Pinned under the content (primary actions), above the home indicator. */
  footer?: ReactNode;
  testID?: string;
}

/** Safe area, scrolling content (text reflows at large font sizes), centred column. */
export function Screen({ children, footer, testID }: ScreenProps) {
  const { colors } = useTheme();
  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: colors.bg }} testID={testID}>
      <ScrollView
        contentContainerStyle={{
          flexGrow: 1,
          padding: layout.screenPadding,
          gap: space[5],
          width: '100%',
          maxWidth: layout.maxContentWidth,
          alignSelf: 'center',
        }}
        keyboardShouldPersistTaps="handled"
      >
        {children}
      </ScrollView>
      {footer ? (
        <View
          style={{
            paddingHorizontal: layout.screenPadding,
            paddingBottom: space[5],
            paddingTop: space[3],
            gap: space[3],
            width: '100%',
            maxWidth: layout.maxContentWidth,
            alignSelf: 'center',
          }}
        >
          {footer}
        </View>
      ) : null}
    </SafeAreaView>
  );
}
