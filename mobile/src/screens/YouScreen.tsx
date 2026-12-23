import { Alert, Pressable, View } from 'react-native';

import type { ThemePref } from '../flow/prefs';
import type { CopyKey, Locale } from '../i18n';
import { useI18n } from '../i18n/I18nProvider';
import { layout, radius, space, useTheme } from '../theme';
import {
  Button,
  Card,
  ListRow,
  Screen,
  SectionTitle,
  SoonPill,
  SyntheticBadge,
  Text,
  VersionTaps,
} from '../ui';
import { initials } from './pix/PixHubScreen';

const THEMES: [ThemePref, CopyKey][] = [
  ['system', 'show.you.theme.system'],
  ['light', 'show.you.theme.light'],
  ['dark', 'show.you.theme.dark'],
];

const LOCALES: [Locale, CopyKey][] = [
  ['pt-BR', 'show.you.language.pt'],
  ['en-US', 'show.you.language.en'],
];

function Choices<K extends string>({
  options,
  selected,
  onSelect,
  label,
}: {
  options: [K, CopyKey][];
  selected: K;
  onSelect: (key: K) => void;
  label: string;
}) {
  const { colors } = useTheme();
  const { t } = useI18n();
  return (
    <View
      accessibilityRole="radiogroup"
      accessibilityLabel={label}
      style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space[2] }}
    >
      {options.map(([key, copy]) => {
        const on = key === selected;
        return (
          <Pressable
            key={key}
            accessibilityRole="radio"
            accessibilityState={{ checked: on }}
            onPress={() => onSelect(key)}
            style={{
              minHeight: layout.hitTargetMin,
              justifyContent: 'center',
              paddingHorizontal: space[4],
              borderRadius: radius.pill,
              borderWidth: 1,
              borderColor: on ? colors.accent : colors.border,
              backgroundColor: on ? colors.accentBg : colors.surface,
            }}
          >
            <Text variant="label" color={on ? 'accent' : 'text2'}>
              {t(copy)}
            </Text>
          </Pressable>
        );
      })}
    </View>
  );
}

/**
 * SHW-50 "Você": working parts (appearance, language, the Security shortcut, "Sobre" with the
 * version line and the demo entry, sign out); showcase rows open "Em breve".
 */
export function YouScreen({
  name,
  account,
  theme,
  locale,
  version,
  onTheme,
  onLocale,
  onSecurity,
  onSoon,
  onSignOut,
  onOpenDemo,
}: {
  name: string;
  /** "0001-000001-7" (agency-account-digit), SYNTHETIC; null while loading. */
  account: string | null;
  theme: ThemePref;
  locale: Locale;
  version: string;
  onTheme: (theme: ThemePref) => void;
  onLocale: (locale: Locale) => void;
  onSecurity: () => void;
  onSoon: () => void;
  onSignOut: () => void;
  onOpenDemo?: () => void;
}) {
  const { colors } = useTheme();
  const { t } = useI18n();
  const [agency, ...rest] = (account ?? '').split('-');
  const askSignOut = () =>
    Alert.alert(t('login.unlock.switch_confirm.title'), t('login.unlock.switch_confirm.body'), [
      { text: t('common.action.cancel'), style: 'cancel' },
      { text: t('login.unlock.switch_confirm.cta'), style: 'destructive', onPress: onSignOut },
    ]);
  return (
    <Screen testID="you" edges={['top', 'left', 'right']}>
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: space[4] }}>
        <View
          style={{
            width: layout.buttonHeight,
            height: layout.buttonHeight,
            borderRadius: radius.pill,
            backgroundColor: colors.accentBg,
            alignItems: 'center',
            justifyContent: 'center',
          }}
        >
          <Text variant="label" color="accent">
            {initials(name)}
          </Text>
        </View>
        <View style={{ flex: 1, gap: space[1] }}>
          <Text variant="title2" accessibilityRole="header">
            {name || t('show.you.title')}
          </Text>
          {account ? (
            <Text color="text2">
              {t('show.you.account', { agency: agency ?? '', account: rest.join('-') })}
            </Text>
          ) : null}
        </View>
      </View>
      <SyntheticBadge />

      <View style={{ gap: space[3] }}>
        <SectionTitle>{t('show.you.theme.label')}</SectionTitle>
        <Choices
          options={THEMES}
          selected={theme}
          onSelect={onTheme}
          label={t('show.you.theme.label')}
        />
      </View>
      <View style={{ gap: space[3] }}>
        <SectionTitle>{t('show.you.language.label')}</SectionTitle>
        <Choices
          options={LOCALES}
          selected={locale}
          onSelect={onLocale}
          label={t('show.you.language.label')}
        />
      </View>

      <View style={{ gap: space[1] }}>
        <ListRow
          title={t('show.you.security')}
          icon="shield"
          onPress={onSecurity}
          testID="you-security"
        />
        {(
          [
            'show.you.personal_data',
            'show.you.documents',
            'show.you.referral',
            'show.you.help',
          ] as const
        ).map((key) => (
          <ListRow
            key={key}
            title={t(key)}
            trailing={<SoonPill />}
            onPress={onSoon}
            accessibilityLabel={`${t(key)}, ${t('show.pill')}`}
          />
        ))}
      </View>

      <Card>
        <Text variant="bodyStrong" accessibilityRole="header">
          {t('show.you.about.label')}
        </Text>
        <Text color="text2">{t('show.you.about.synthetic')}</Text>
        <VersionTaps version={version} onOpenDemo={onOpenDemo} />
      </Card>
      <Button
        label={t('login.unlock.switch_confirm.cta')}
        variant="tertiary"
        onPress={askSignOut}
      />
    </Screen>
  );
}
