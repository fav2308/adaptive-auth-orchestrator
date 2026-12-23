import { Switch as RNSwitch, View } from 'react-native';

import { layout, space, useTheme } from '../theme';
import { Text } from './Text';

export interface SwitchProps {
  label: string;
  value: boolean;
  onValueChange: (value: boolean) => void;
  disabled?: boolean;
  testID?: string;
}

/** A labelled switch row (48 pt), read as "label, on/off" by screen readers. */
export function Switch({ label, value, onValueChange, disabled = false, testID }: SwitchProps) {
  const { colors } = useTheme();
  return (
    <View
      style={{
        flexDirection: 'row',
        alignItems: 'center',
        gap: space[4],
        minHeight: layout.hitTargetMin,
      }}
    >
      <Text variant="bodyStrong" style={{ flex: 1 }} importantForAccessibility="no">
        {label}
      </Text>
      <RNSwitch
        accessibilityRole="switch"
        accessibilityLabel={label}
        accessibilityState={{ checked: value, disabled }}
        value={value}
        disabled={disabled}
        onValueChange={onValueChange}
        trackColor={{ false: colors.borderStrong, true: colors.accentStrong }}
        thumbColor={colors.surface}
        ios_backgroundColor={colors.borderStrong}
        testID={testID}
      />
    </View>
  );
}
