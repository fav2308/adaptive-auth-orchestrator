import { Pressable, View } from 'react-native';

import type { CopyKey } from '../../i18n';
import { useI18n } from '../../i18n/I18nProvider';
import type { RecentRecipient } from '../../flow/pixFlow';
import { layout, radius, space, useTheme } from '../../theme';
import { Card, Icon, ListRow, Screen, SectionTitle, SoonPill, Text, type IconName } from '../../ui';

const SHOWCASE: [CopyKey, IconName][] = [
  ['pix.hub.receive', 'arrowIn'],
  ['pix.hub.copy_paste', 'copy'],
  ['pix.hub.scan', 'qr'],
  ['pix.hub.keys', 'key'],
];

/** Initials for a contact avatar (never a photo). */
export function initials(name: string | null | undefined): string {
  return (name ?? '')
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]!.toUpperCase())
    .join('');
}

/** PIX-01, the Pix tab: "Enviar" works; the rest is a showcase marked "Em breve". */
export function PixHubScreen({
  recents,
  onSend,
  onRecent,
  onShowcase,
  onLimits,
}: {
  recents: readonly RecentRecipient[];
  onSend: () => void;
  onRecent: (recent: RecentRecipient) => void;
  onShowcase: () => void;
  onLimits: () => void;
}) {
  const { colors } = useTheme();
  const { t } = useI18n();
  return (
    <Screen testID="pix-hub" edges={['top', 'left', 'right']}>
      <Text variant="title1" accessibilityRole="header">
        {t('pix.hub.title')}
      </Text>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space[3] }}>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel={t('pix.hub.send')}
          onPress={onSend}
          testID="pix-send"
          style={{ flexGrow: 1, flexBasis: '45%' }}
        >
          <Card style={{ borderColor: colors.accentBorder, backgroundColor: colors.accentBg }}>
            <Icon name="arrowOut" />
            <Text variant="bodyStrong" color="accent">
              {t('pix.hub.send')}
            </Text>
          </Card>
        </Pressable>
        {SHOWCASE.map(([label, icon]) => (
          <Pressable
            key={label}
            accessibilityRole="button"
            accessibilityLabel={`${t(label)}, ${t('show.pill')}`}
            onPress={onShowcase}
            style={{ flexGrow: 1, flexBasis: '45%' }}
          >
            <Card>
              <Icon name={icon} color="muted" />
              <Text variant="bodyStrong">{t(label)}</Text>
              <SoonPill />
            </Card>
          </Pressable>
        ))}
      </View>
      <ListRow title={t('pix.hub.limits')} icon="shield" onPress={onLimits} testID="pix-limits" />
      <View style={{ gap: space[3] }}>
        <SectionTitle>{t('pix.hub.recents')}</SectionTitle>
        {recents.length === 0 ? (
          <Text color="text2">{t('pix.hub.recents_empty')}</Text>
        ) : (
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space[4] }}>
            {recents.map((recent) => (
              <Pressable
                key={recent.key}
                accessibilityRole="button"
                accessibilityLabel={recent.recipient.name}
                onPress={() => onRecent(recent)}
                style={{ alignItems: 'center', gap: space[2], minWidth: layout.hitTargetMin }}
              >
                <View
                  style={{
                    width: layout.buttonHeight,
                    height: layout.buttonHeight,
                    borderRadius: radius.pill,
                    backgroundColor: colors.surface2,
                    alignItems: 'center',
                    justifyContent: 'center',
                  }}
                >
                  <Text variant="label">{initials(recent.recipient.name)}</Text>
                </View>
                <Text variant="caption">{recent.recipient.name}</Text>
              </Pressable>
            ))}
          </View>
        )}
      </View>
    </Screen>
  );
}
