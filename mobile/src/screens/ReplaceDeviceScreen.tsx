import { useState } from 'react';
import { Pressable, View } from 'react-native';

import type { ErrorCopy } from '../api/errors';
import type { BoundDevice } from '../api/types';
import { formatShortDate } from '../format/date';
import { useI18n } from '../i18n/I18nProvider';
import { layout, radius, space, useTheme } from '../theme';
import { Banner, Button, Screen, Text } from '../ui';

export interface ReplaceDeviceScreenProps {
  devices: BoundDevice[];
  busy: boolean;
  error: ErrorCopy | null;
  onReplace: (bindingId: string) => void;
}

/**
 * LOG-13: two installs are bound; pick the one this install replaces. The bank keeps no model
 * or OS name (security center: "the app labels 'this phone' itself"), so a row shows when the
 * phone was bound and last used.
 */
export function ReplaceDeviceScreen({ devices, busy, error, onReplace }: ReplaceDeviceScreenProps) {
  const { colors } = useTheme();
  const { t, locale } = useI18n();
  const [selected, setSelected] = useState<string | null>(null);
  return (
    <Screen
      testID="replace-device"
      footer={
        <Button
          label={t('login.replace.cta')}
          disabled={selected === null}
          loading={busy}
          onPress={() => selected && onReplace(selected)}
        />
      }
    >
      <Text variant="title2" accessibilityRole="header">
        {t('login.replace.title')}
      </Text>
      <Text color="text2">{t('login.replace.body')}</Text>
      <View accessibilityRole="radiogroup" style={{ gap: space[3] }}>
        {devices.map((d) => {
          const checked = selected === d.binding_id;
          const bound = t('login.replace.bound_on', { date: formatShortDate(d.bound_at, locale) });
          const last = t('login.replace.last_access', {
            relative: formatShortDate(d.last_seen_at, locale),
          });
          return (
            <Pressable
              key={d.binding_id}
              accessibilityRole="radio"
              accessibilityState={{ checked, disabled: busy }}
              accessibilityLabel={`${bound}. ${last}`}
              disabled={busy}
              onPress={() => setSelected(d.binding_id)}
              style={{
                minHeight: layout.listItemMinHeight,
                padding: layout.cardPadding,
                borderRadius: radius.md,
                borderWidth: checked ? 2 : 1,
                borderColor: checked ? colors.accent : colors.border,
                backgroundColor: checked ? colors.accentBg : colors.surface,
                flexDirection: 'row',
                alignItems: 'center',
                gap: space[4],
              }}
            >
              <View
                style={{
                  width: layout.iconSize.md,
                  height: layout.iconSize.md,
                  borderRadius: radius.pill,
                  borderWidth: 2,
                  borderColor: checked ? colors.accent : colors.borderStrong,
                  alignItems: 'center',
                  justifyContent: 'center',
                }}
              >
                {checked ? (
                  <View
                    style={{
                      width: space[3],
                      height: space[3],
                      borderRadius: radius.pill,
                      backgroundColor: colors.accent,
                    }}
                  />
                ) : null}
              </View>
              <View style={{ flex: 1, gap: space[1] }}>
                <Text variant="bodyStrong">{bound}</Text>
                <Text variant="footnote" color="muted">
                  {last}
                </Text>
              </View>
            </Pressable>
          );
        })}
      </View>
      <Text variant="footnote" color="muted">
        {t('login.replace.note')}
      </Text>
      {error ? (
        <Banner
          variant="danger"
          title={t(error.title, error.params)}
          body={error.body ? t(error.body) : undefined}
          alert
        />
      ) : null}
    </Screen>
  );
}
