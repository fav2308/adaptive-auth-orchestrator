/**
 * The Security tab (security-center.md): SEC-01 hub, SEC-10 trusted phones, SEC-15 recent
 * logins, SEC-20 Pix limits. SEC-40 is `SignalsScreen`. Reads only: the bank has no endpoint yet
 * for un-trusting a phone, changing a limit, the password, codes or "Não fui eu", so those
 * actions show the "Em breve" state (showcase.md `ComingSoon`).
 */
import { View } from 'react-native';

import type { DeviceInfo, Devices, LoginLine, PixLimits } from '../../api/types';
import { formatDateTime, formatShortDate } from '../../format/date';
import { formatBRL } from '../../format/money';
import type { CopyKey } from '../../i18n';
import { useI18n } from '../../i18n/I18nProvider';
import type { Protection } from '../../pix/activity';
import { space, useTheme } from '../../theme';
import {
  BackButton,
  Banner,
  Button,
  Card,
  Icon,
  ListRow,
  Loading,
  Pill,
  Screen,
  SectionTitle,
  SoonPill,
  Text,
} from '../../ui';

export type Load<T> = { kind: 'loading' } | { kind: 'ready'; value: T } | { kind: 'error' };

function LoadError({ onRetry }: { onRetry: () => void }) {
  const { t } = useI18n();
  return (
    <View style={{ gap: space[3] }}>
      <Text color="text2" accessibilityRole="alert">
        {t('common.error.load')}
      </Text>
      <Button label={t('common.action.retry')} variant="secondary" onPress={onRetry} />
    </View>
  );
}

const PROTECTION: Record<Protection, [CopyKey, CopyKey]> = {
  ok: ['home.protected.title.ok', 'home.protected.body.ok'],
  basic: ['home.protected.title.basic', 'home.protected.body.basic'],
  attention: ['home.protected.title.attention', 'home.protected.body.attention'],
};

/** SEC-01: the protection state, "Não fui eu" always visible, then access, money, data. */
export function SecurityHubScreen({
  protection,
  trustedCount,
  onReport,
  onDevices,
  onLogins,
  onSoon,
  onLimits,
  onSignals,
}: {
  protection: Protection;
  trustedCount: number | null;
  onReport: () => void;
  onDevices: () => void;
  onLogins: () => void;
  onSoon: () => void;
  onLimits: () => void;
  onSignals: () => void;
}) {
  const { t } = useI18n();
  const [title, body] = PROTECTION[protection];
  return (
    <Screen testID="security-hub" edges={['top', 'left', 'right']}>
      <Text variant="title1" accessibilityRole="header">
        {t('sec.hub.title')}
      </Text>
      <Card testID="security-protection">
        <View style={{ flexDirection: 'row', gap: space[3], alignItems: 'center' }}>
          <Icon name="shield" color={protection === 'attention' ? 'warning' : 'ok'} />
          <Text variant="bodyStrong" style={{ flex: 1 }}>
            {t(title)}
          </Text>
        </View>
        <Text color="text2">{t(body)}</Text>
      </Card>
      <Card>
        <ListRow
          title={t('sec.hub.report')}
          icon="alert"
          trailing={<SoonPill />}
          onPress={onReport}
          accessibilityLabel={`${t('sec.hub.report')}, ${t('show.pill')}`}
          testID="sec-report"
        />
      </Card>
      <View style={{ gap: space[1] }}>
        <SectionTitle>{t('sec.hub.section.access')}</SectionTitle>
        <ListRow
          title={t('sec.hub.devices')}
          icon="phoneLink"
          trailing={trustedCount === null ? undefined : String(trustedCount)}
          onPress={onDevices}
          testID="sec-devices"
        />
        <ListRow title={t('sec.hub.logins')} icon="clock" onPress={onLogins} testID="sec-logins" />
        <ListRow
          title={t('sec.hub.password')}
          icon="key"
          trailing={<SoonPill />}
          onPress={onSoon}
          accessibilityLabel={`${t('sec.hub.password')}, ${t('show.pill')}`}
        />
        <ListRow
          title={t('sec.hub.codes.label')}
          icon="message"
          trailing={<SoonPill />}
          onPress={onSoon}
          accessibilityLabel={`${t('sec.hub.codes.label')}, ${t('show.pill')}`}
        />
      </View>
      <View style={{ gap: space[1] }}>
        <SectionTitle>{t('sec.hub.section.money')}</SectionTitle>
        <ListRow
          title={t('sec.hub.limits')}
          icon="exchange"
          onPress={onLimits}
          testID="sec-limits"
        />
      </View>
      <View style={{ gap: space[1] }}>
        <SectionTitle>{t('sec.hub.section.data')}</SectionTitle>
        <ListRow
          title={t('sec.hub.signals')}
          icon="wave"
          onPress={onSignals}
          testID="open-signals"
        />
        <ListRow
          title={t('sec.hub.privacy')}
          icon="user"
          trailing={<SoonPill />}
          onPress={onSoon}
          accessibilityLabel={`${t('sec.hub.privacy')}, ${t('show.pill')}`}
        />
      </View>
    </Screen>
  );
}

/** "iPhone · iOS 18" for this phone (no model name is collected); nothing for others. */
export function thisPhoneLabel(platform: string, osMajor: number | null): string {
  const name = platform === 'ios' ? 'iPhone' : 'Android';
  const os = platform === 'ios' ? 'iOS' : 'Android';
  return osMajor ? `${name} · ${os} ${osMajor}` : name;
}

function DeviceCard({
  device,
  thisLabel,
  onUntrust,
}: {
  device: DeviceInfo;
  thisLabel: string;
  onUntrust: () => void;
}) {
  const { t, locale } = useI18n();
  return (
    <Card testID={`device-${device.binding_id}`}>
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: space[3] }}>
        <Icon name="phoneLink" />
        <Text variant="bodyStrong" style={{ flex: 1 }}>
          {device.this_device
            ? thisLabel
            : t('sec.devices.since', { date: formatShortDate(device.bound_at, locale) })}
        </Text>
        {device.this_device ? <Pill variant="info" label={t('sec.devices.this')} /> : null}
      </View>
      {device.this_device ? (
        <Text color="text2">
          {t('sec.devices.since', { date: formatShortDate(device.bound_at, locale) })}
        </Text>
      ) : null}
      <Text variant="footnote" color="muted">
        {t('sec.devices.last_access', { relative: formatDateTime(device.last_seen_at, locale) })}
      </Text>
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: space[2] }}>
        <Button
          label={t(device.this_device ? 'sec.devices.leave_this' : 'sec.devices.untrust')}
          variant="tertiary"
          onPress={onUntrust}
        />
        <SoonPill />
      </View>
    </Card>
  );
}

/** SEC-10: up to 2 trusted phones and the previous ones (history only). */
export function DevicesScreen({
  state,
  thisLabel,
  onRetry,
  onBack,
  onUntrust,
}: {
  state: Load<Devices>;
  thisLabel: string;
  onRetry: () => void;
  onBack: () => void;
  onUntrust: () => void;
}) {
  const { t, locale } = useI18n();
  return (
    <Screen testID="sec-devices-screen">
      <BackButton onPress={onBack} />
      <Text variant="title1" accessibilityRole="header">
        {t('sec.devices.title')}
      </Text>
      {state.kind === 'loading' ? <Loading rows={2} /> : null}
      {state.kind === 'error' ? <LoadError onRetry={onRetry} /> : null}
      {state.kind === 'ready' ? (
        <>
          {state.value.trusted.map((d) => (
            <DeviceCard key={d.binding_id} device={d} thisLabel={thisLabel} onUntrust={onUntrust} />
          ))}
          <Text variant="footnote" color="muted">
            {t('sec.devices.limit_note')}
          </Text>
          {state.value.previous.length > 0 ? (
            <View style={{ gap: space[1] }}>
              <SectionTitle>{t('sec.devices.previous')}</SectionTitle>
              {state.value.previous.map((d) => (
                <ListRow
                  key={d.binding_id}
                  icon="phoneLink"
                  title={`${formatShortDate(d.bound_at, locale)} – ${d.unbound_at ? formatShortDate(d.unbound_at, locale) : ''}`}
                  subtitle={t('sec.devices.previous_status')}
                />
              ))}
            </View>
          ) : null}
        </>
      ) : null}
    </Screen>
  );
}

const LOGIN_ROW: Record<string, CopyKey> = {
  ok: 'sec.logins.row.ok',
  blocked: 'sec.logins.row.blocked',
  face: 'sec.logins.row.confirmed_face',
  code: 'sec.logins.row.confirmed_code',
  password: 'sec.logins.row.confirmed_password',
};

export function loginRowKey(line: LoginLine): CopyKey {
  if (line.result === 'confirmed') return LOGIN_ROW[line.factor_family ?? 'password']!;
  if (line.result === 'blocked') return LOGIN_ROW.blocked!;
  return LOGIN_ROW.ok!;
}

/** SEC-15: the last 30 days by state, a state-level region at most, "Não fui eu". */
export function LoginsScreen({
  state,
  onRetry,
  onBack,
  onNotMe,
}: {
  state: Load<LoginLine[]>;
  onRetry: () => void;
  onBack: () => void;
  onNotMe: () => void;
}) {
  const { colors } = useTheme();
  const { t, locale } = useI18n();
  return (
    <Screen testID="sec-logins-screen">
      <BackButton onPress={onBack} />
      <Text variant="title1" accessibilityRole="header">
        {t('sec.logins.title')}
      </Text>
      <Text color="text2">{t('sec.logins.period')}</Text>
      {state.kind === 'loading' ? <Loading rows={4} /> : null}
      {state.kind === 'error' ? <LoadError onRetry={onRetry} /> : null}
      {state.kind === 'ready' && state.value.length <= 1 ? (
        <Text color="text2" testID="logins-empty">
          {t('sec.logins.empty')}
        </Text>
      ) : null}
      {state.kind === 'ready'
        ? state.value.map((line, i) => {
            const blocked = line.result === 'blocked';
            const region = line.region ?? t('sec.logins.no_region');
            const when = formatDateTime(line.occurred_at, locale);
            return (
              <View
                key={`${line.occurred_at}-${i}`}
                accessible
                accessibilityLabel={[
                  t(loginRowKey(line)),
                  region,
                  when,
                  line.this_device ? t('sec.devices.this') : null,
                ]
                  .filter(Boolean)
                  .join(', ')}
                style={{
                  flexDirection: 'row',
                  gap: space[4],
                  paddingVertical: space[3],
                  borderBottomWidth: 1,
                  borderBottomColor: colors.border,
                }}
              >
                <Icon name={blocked ? 'alert' : 'shield'} color={blocked ? 'danger' : 'ok'} />
                <View style={{ flex: 1, gap: space[1] }}>
                  <Text variant="bodyStrong">{t(loginRowKey(line))}</Text>
                  <Text variant="footnote" color="muted">
                    {`${region} · ${when}`}
                  </Text>
                  {line.this_device ? <Pill variant="info" label={t('sec.devices.this')} /> : null}
                </View>
              </View>
            );
          })
        : null}
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: space[2] }}>
        <Button label={t('sec.logins.not_me')} variant="tertiary" onPress={onNotMe} />
        <SoonPill />
      </View>
    </Screen>
  );
}

function PeriodCard({
  title,
  perPix,
  perDay,
  onAdjust,
}: {
  title: string;
  perPix: string;
  perDay: string;
  onAdjust: () => void;
}) {
  const { t } = useI18n();
  return (
    <Card>
      <Text variant="bodyStrong" accessibilityRole="header">
        {title}
      </Text>
      <View
        accessible
        accessibilityLabel={`${t('sec.limits.per_pix')}: ${perPix}`}
        style={{ flexDirection: 'row' }}
      >
        <Text color="text2" style={{ flex: 1 }}>
          {t('sec.limits.per_pix')}
        </Text>
        <Text variant="amountM">{perPix}</Text>
      </View>
      <View
        accessible
        accessibilityLabel={`${t('sec.limits.per_day')}: ${perDay}`}
        style={{ flexDirection: 'row' }}
      >
        <Text color="text2" style={{ flex: 1 }}>
          {t('sec.limits.per_day')}
        </Text>
        <Text variant="amountM">{perDay}</Text>
      </View>
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: space[2] }}>
        <Button label={t('sec.limits.adjust')} variant="tertiary" onPress={onAdjust} />
        <SoonPill />
      </View>
    </Card>
  );
}

/** SEC-20: day and night limits (read-only for now) and the new-account rule (Q-P1). */
export function LimitsScreen({
  state,
  onRetry,
  onBack,
  onAdjust,
}: {
  state: Load<PixLimits>;
  onRetry: () => void;
  onBack: () => void;
  onAdjust: () => void;
}) {
  const { t, locale } = useI18n();
  return (
    <Screen testID="sec-limits-screen">
      <BackButton onPress={onBack} />
      <Text variant="title1" accessibilityRole="header">
        {t('sec.limits.title')}
      </Text>
      {state.kind === 'loading' ? <Loading rows={2} /> : null}
      {state.kind === 'error' ? <LoadError onRetry={onRetry} /> : null}
      {state.kind === 'ready' ? (
        <>
          <PeriodCard
            title={t('sec.limits.day')}
            perPix={formatBRL(state.value.day.per_pix_brl, locale)}
            perDay={formatBRL(state.value.day.per_day_brl, locale)}
            onAdjust={onAdjust}
          />
          <PeriodCard
            title={t('sec.limits.night')}
            perPix={formatBRL(state.value.night.per_pix_brl, locale)}
            perDay={formatBRL(state.value.night.per_day_brl, locale)}
            onAdjust={onAdjust}
          />
        </>
      ) : null}
      <Banner variant="info" title={t('sec.limits.new_account_info')} />
    </Screen>
  );
}
