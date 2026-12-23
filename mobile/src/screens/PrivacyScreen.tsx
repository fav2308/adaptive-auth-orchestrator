import { useState } from 'react';
import { Pressable, View } from 'react-native';

import { useI18n } from '../i18n/I18nProvider';
import { layout, radius, space, useTheme } from '../theme';
import { Button, Icon, Screen, Text, type IconName } from '../ui';

export interface PrivacyScreenProps {
  onAccept: () => void;
  onOpenNotice: () => void;
  onOpenTerms: () => void;
}

const ITEMS: [IconName, 'device' | 'place' | 'network' | 'rhythm'][] = [
  ['phoneLink', 'device'],
  ['pin', 'place'],
  ['wifi', 'network'],
  ['wave', 'rhythm'],
];

/**
 * ONB-02 Privacy and consent: what Orla reads, what leaves the phone, what for, for how long
 * (`onb.privacy.retention`), and that the person can turn signals off. Shown once per install,
 * before anything is read or sent. Nothing is asked of the OS here.
 */
export function PrivacyScreen({ onAccept, onOpenNotice, onOpenTerms }: PrivacyScreenProps) {
  const { t } = useI18n();
  const { colors } = useTheme();
  const [checked, setChecked] = useState(false);
  const [nudged, setNudged] = useState(false);
  return (
    <Screen
      testID="privacy"
      footer={
        <Button
          label={t('common.action.continue')}
          onPress={() => (checked ? onAccept() : setNudged(true))}
        />
      }
    >
      <Text variant="title2" accessibilityRole="header">
        {t('onb.privacy.title')}
      </Text>
      <View style={{ gap: space[4] }}>
        {ITEMS.map(([icon, key]) => (
          <View key={key} style={{ flexDirection: 'row', gap: space[4], alignItems: 'center' }}>
            <Icon name={icon} />
            <Text style={{ flex: 1 }}>{t(`onb.privacy.item.${key}`)}</Text>
          </View>
        ))}
      </View>
      <View
        accessible
        style={{
          backgroundColor: colors.accentBg,
          borderColor: colors.accentBorder,
          borderWidth: 1,
          borderRadius: radius.md,
          padding: layout.cardPadding,
          gap: space[2],
        }}
      >
        <Text variant="bodyStrong">{t('onb.privacy.leaves.title')}</Text>
        <Text variant="callout" color="text2">
          {t('onb.privacy.leaves.body')}
        </Text>
      </View>
      <Text>{t('onb.privacy.purpose')}</Text>
      <Text>{t('onb.privacy.retention')}</Text>
      <Text color="text2">{t('onb.privacy.control')}</Text>
      <View style={{ flexDirection: 'row', gap: space[3], flexWrap: 'wrap' }}>
        <Button label={t('onb.privacy.notice_link')} variant="tertiary" onPress={onOpenNotice} />
        <Button label={t('onb.privacy.terms_link')} variant="tertiary" onPress={onOpenTerms} />
      </View>
      <Pressable
        accessibilityRole="checkbox"
        accessibilityLabel={t('onb.privacy.accept')}
        accessibilityState={{ checked }}
        onPress={() => {
          setChecked(!checked);
          setNudged(false);
        }}
        style={{
          flexDirection: 'row',
          alignItems: 'center',
          gap: space[4],
          minHeight: layout.hitTargetMin,
        }}
        testID="privacy-accept"
      >
        <View
          style={{
            width: space[7],
            height: space[7],
            borderRadius: radius.xs,
            borderWidth: 2,
            borderColor: nudged ? colors.danger : colors.borderStrong,
            backgroundColor: checked ? colors.accentStrong : 'transparent',
            alignItems: 'center',
            justifyContent: 'center',
          }}
        >
          {checked ? <Icon name="check" color="onAccent" size={layout.iconSize.md} /> : null}
        </View>
        <Text style={{ flex: 1 }}>{t('onb.privacy.accept')}</Text>
      </Pressable>
      {!checked ? (
        <Text
          variant="footnote"
          color={nudged ? 'danger' : 'muted'}
          accessibilityRole={nudged ? 'alert' : 'text'}
        >
          {t('onb.privacy.accept_required')}
        </Text>
      ) : null}
    </Screen>
  );
}
