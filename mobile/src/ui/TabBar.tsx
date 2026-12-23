import { Pressable, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { layout, space, useTheme } from '../theme';
import { Icon, type IconName } from './Icon';
import { Text } from './Text';

export interface TabItem<K extends string> {
  key: K;
  label: string;
  icon: IconName;
}

/**
 * `TabBar` (components.md §10): 4 items, icon and label always, 64 pt, the selected one in
 * the accent colour and announced as selected.
 */
export function TabBar<K extends string>({
  items,
  selected,
  onSelect,
}: {
  items: readonly TabItem<K>[];
  selected: K;
  onSelect: (key: K) => void;
}) {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  return (
    <View
      accessibilityRole="tablist"
      style={{
        flexDirection: 'row',
        minHeight: layout.tabBarHeight + insets.bottom,
        paddingBottom: insets.bottom,
        borderTopWidth: 1,
        borderTopColor: colors.border,
        backgroundColor: colors.surface,
      }}
    >
      {items.map((item) => {
        const active = item.key === selected;
        return (
          <Pressable
            key={item.key}
            accessibilityRole="tab"
            accessibilityLabel={item.label}
            accessibilityState={{ selected: active }}
            onPress={() => onSelect(item.key)}
            testID={`tab-${item.key}`}
            style={{
              flex: 1,
              minHeight: layout.tabBarHeight,
              alignItems: 'center',
              justifyContent: 'center',
              gap: space[1],
            }}
          >
            <Icon name={item.icon} color={active ? 'accent' : 'muted'} />
            <Text variant="caption" color={active ? 'accent' : 'muted'} align="center">
              {item.label}
            </Text>
          </Pressable>
        );
      })}
    </View>
  );
}
