import { useState } from 'react';
import { View } from 'react-native';

import { useI18n } from '../i18n/I18nProvider';
import type { AppSignalsV1 } from '../signals/appSignals';
import type { PermissionState } from '../signals/sensors';
import type { SignalPrefs } from '../signals/settings';
import { layout, radius, space, useTheme } from '../theme';
import { Button, Icon, Screen, Switch, Text, type IconName } from '../ui';

type T = ReturnType<typeof useI18n>['t'];

/**
 * SEC-40 "what was sent on the last access": one line per section, with the exact derived
 * values of the last payload as the app built it (kept in memory only).
 */
export function lastSentLines(signals: AppSignalsV1, t: T): string[] {
  const off = (title: string) => `${title}: ${t('sec.signals.last_sent.off')}`;
  const lines: string[] = [];
  const { geo, network, typing, touch, device } = signals;

  if (geo?.geohash) lines.push(t('sec.signals.last_sent.area', { geohash: geo.geohash }));
  else if (geo?.permission === 'denied') {
    lines.push(`${t('sec.signals.geo.title')}: ${t('sec.signals.geo.os_off')}`);
  } else lines.push(off(t('sec.signals.geo.title')));

  if (network?.kind === 'wifi') {
    lines.push(t('sec.signals.last_sent.network_wifi', { hash: network.wifi_hash ?? '—' }));
  } else if (network?.kind === 'cellular') {
    lines.push(t('sec.signals.last_sent.network_cellular'));
  } else lines.push(t('sec.signals.last_sent.network_unknown'));

  if (typing) {
    lines.push(
      t(
        typing.field === 'password'
          ? 'sec.signals.last_sent.typing_password'
          : 'sec.signals.last_sent.typing_pix_amount',
        { count: typing.sample_size, mean: typing.interval_mean_ms },
      ),
    );
  } else lines.push(off(t('sec.signals.rhythm.title')));

  if (touch) lines.push(t('sec.signals.last_sent.touch', { count: touch.tap_count }));

  if (device) {
    lines.push(
      t('sec.signals.last_sent.device', {
        platform: device.platform === 'ios' ? 'iOS' : 'Android',
        os_major: device.os_major,
        physical:
          device.physical === null
            ? '—'
            : t(
                device.physical
                  ? 'sec.signals.last_sent.physical_yes'
                  : 'sec.signals.last_sent.physical_no',
              ),
        rooted: t(
          device.rooted === null
            ? 'sec.signals.last_sent.rooted_unknown'
            : device.rooted
              ? 'sec.signals.last_sent.rooted_yes'
              : 'sec.signals.last_sent.rooted_no',
        ),
      }),
    );
  } else lines.push(off(t('sec.signals.device.title')));

  lines.push(
    signals.source === 'scenario'
      ? t('sec.signals.last_sent.source_scenario', { scenario: signals.scenario ?? '' })
      : t('sec.signals.last_sent.source_device'),
  );
  return lines;
}

export interface SignalsScreenProps {
  prefs: SignalPrefs;
  /** The OS location permission (null while unknown). */
  location: PermissionState | null;
  platform: 'ios' | 'android' | string;
  lastSent: AppSignalsV1 | null;
  onToggle: (name: keyof SignalPrefs, on: boolean) => void;
  onAskLocation: () => void;
  onOpenSettings: () => void;
  onClose: () => void;
}

function Card({
  icon,
  title,
  children,
}: {
  icon: IconName;
  title: string;
  children: React.ReactNode;
}) {
  const { colors } = useTheme();
  return (
    <View
      style={{
        backgroundColor: colors.surface,
        borderColor: colors.border,
        borderWidth: 1,
        borderRadius: radius.md,
        padding: layout.cardPadding,
        gap: space[3],
      }}
    >
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: space[3] }}>
        <Icon name={icon} />
        <Text variant="title3" accessibilityRole="header" style={{ flex: 1 }}>
          {title}
        </Text>
      </View>
      {children}
    </View>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <View accessible style={{ gap: space[1] }}>
      <Text variant="overline" color="muted">
        {label.toUpperCase()}
      </Text>
      <Text variant="callout">{value}</Text>
    </View>
  );
}

/** SEC-40 What we read from your phone: one card per signal, the switches, the last payload. */
export function SignalsScreen({
  prefs,
  location,
  platform,
  lastSent,
  onToggle,
  onAskLocation,
  onOpenSettings,
  onClose,
}: SignalsScreenProps) {
  const { t } = useI18n();
  const { colors } = useTheme();
  const [showLast, setShowLast] = useState(false);
  const reads = t('sec.signals.reads');
  const leaves = t('sec.signals.leaves');
  const purpose = t('sec.signals.purpose');
  const ifOff = t('sec.signals.if_off');
  const osDenied = location?.status === 'denied';
  return (
    <Screen
      testID="signals"
      footer={<Button label={t('common.action.close')} variant="tertiary" onPress={onClose} />}
    >
      <Text variant="title2" accessibilityRole="header">
        {t('sec.signals.title')}
      </Text>

      <Card icon="phoneLink" title={t('sec.signals.device.title')}>
        <Row label={reads} value={t('sec.signals.device.reads')} />
        <Row label={leaves} value={t('sec.signals.device.leaves')} />
        <Row label={purpose} value={t('sec.signals.device.purpose')} />
        <Text variant="footnote" color="text2">
          {t('sec.signals.device.control')}
        </Text>
      </Card>

      <Card icon="pin" title={t('sec.signals.geo.title')}>
        <Switch
          label={t('sec.signals.geo.title')}
          value={prefs.geo}
          onValueChange={(on) => onToggle('geo', on)}
          testID="switch-geo"
        />
        <Row label={reads} value={t('sec.signals.geo.reads')} />
        <Row label={leaves} value={t('sec.signals.geo.leaves')} />
        <Row label={purpose} value={t('sec.signals.geo.purpose')} />
        <Row label={ifOff} value={t('sec.signals.geo.if_off')} />
        {prefs.geo && osDenied ? (
          <>
            <Text variant="footnote" color="warning">
              {t('sec.signals.geo.os_off')}
            </Text>
            {location?.canAskAgain ? (
              <Button label={t('onb.location.cta')} variant="secondary" onPress={onAskLocation} />
            ) : (
              <Button
                label={t('common.action.open_settings')}
                variant="secondary"
                onPress={onOpenSettings}
              />
            )}
          </>
        ) : null}
        {prefs.geo && location?.status === 'undetermined' ? (
          <Button label={t('onb.location.cta')} variant="secondary" onPress={onAskLocation} />
        ) : null}
      </Card>

      <Card icon="wifi" title={t('sec.signals.wifi.title')}>
        <Switch
          label={t('sec.signals.wifi.title')}
          value={prefs.wifi}
          onValueChange={(on) => onToggle('wifi', on)}
          testID="switch-wifi"
        />
        <Row label={reads} value={t('sec.signals.wifi.reads')} />
        <Row label={leaves} value={t('sec.signals.wifi.leaves')} />
        <Row label={purpose} value={t('sec.signals.wifi.purpose')} />
        <Row label={ifOff} value={t('sec.signals.wifi.if_off')} />
        {platform === 'android' ? (
          <Text variant="footnote" color="text2">
            {t('sec.signals.wifi.android_note')}
          </Text>
        ) : null}
      </Card>

      <Card icon="wave" title={t('sec.signals.rhythm.title')}>
        <Switch
          label={t('sec.signals.rhythm.title')}
          value={prefs.rhythm}
          onValueChange={(on) => onToggle('rhythm', on)}
          testID="switch-rhythm"
        />
        <Row label={reads} value={t('sec.signals.rhythm.reads')} />
        <Row label={leaves} value={t('sec.signals.rhythm.leaves')} />
        <Row label={purpose} value={t('sec.signals.rhythm.purpose')} />
        <Row label={ifOff} value={t('sec.signals.rhythm.if_off')} />
      </Card>

      <Card icon="sim" title={t('sec.signals.sim.title')}>
        <Text variant="callout">{t('sec.signals.sim.body')}</Text>
        <Text variant="footnote" color="text2">
          {t('sec.signals.sim.control')}
        </Text>
      </Card>

      <Button
        label={t('sec.signals.last_sent.cta')}
        variant="secondary"
        onPress={() => setShowLast(!showLast)}
        accessibilityState={{ expanded: showLast }}
      />
      {showLast ? (
        <View
          testID="last-sent"
          style={{
            backgroundColor: colors.surface2,
            borderRadius: radius.md,
            padding: layout.cardPadding,
            gap: space[2],
          }}
        >
          <Text variant="bodyStrong" accessibilityRole="header">
            {t('sec.signals.last_sent.title')}
          </Text>
          {lastSent ? (
            lastSentLines(lastSent, t).map((line) => (
              <Text key={line} variant="mono">
                {line}
              </Text>
            ))
          ) : (
            <Text color="text2">{t('sec.signals.last_sent.empty')}</Text>
          )}
          <Text variant="footnote" color="text2">
            {t('sec.signals.last_sent.note')}
          </Text>
        </View>
      ) : null}

      <View accessible style={{ gap: space[2] }}>
        <Text variant="bodyStrong">{t('sec.signals.how_we_decide.title')}</Text>
        <Text variant="callout" color="text2">
          {t('sec.signals.how_we_decide.body')}
        </Text>
        <Text variant="callout" color="text2">
          {t('sec.signals.how_we_decide.people')}
        </Text>
      </View>
    </Screen>
  );
}
