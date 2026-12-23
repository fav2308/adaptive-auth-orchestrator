import { Pressable, View } from 'react-native';

import { dayOf, formatShortDate } from '../format/date';
import type { CopyKey } from '../i18n';
import { useI18n } from '../i18n/I18nProvider';
import { filterRows, type ActivityFilter, type ActivityRow } from '../pix/activity';
import { layout, radius, space, useTheme } from '../theme';
import { BackButton, Button, Loading, Screen, SectionTitle, Text } from '../ui';
import { ActivityList } from './ActivityList';

export type StatementState =
  { kind: 'loading' } | { kind: 'ready'; rows: ActivityRow[] } | { kind: 'error' };

const FILTERS: [ActivityFilter, CopyKey][] = [
  ['all', 'home.statement.filter.all'],
  ['in', 'home.statement.filter.in'],
  ['out', 'home.statement.filter.out'],
  ['review', 'home.statement.filter.review'],
];

/** HOME-02: grouped by day, filter chips; held Pix included as "Em análise". */
export function StatementScreen({
  state,
  filter,
  hidden,
  now,
  onFilter,
  onOpen,
  onRetry,
  onBack,
}: {
  state: StatementState;
  filter: ActivityFilter;
  hidden: boolean;
  now: number;
  onFilter: (filter: ActivityFilter) => void;
  onOpen: (row: ActivityRow) => void;
  onRetry: () => void;
  onBack: () => void;
}) {
  const { colors } = useTheme();
  const { t, locale } = useI18n();
  const rows = state.kind === 'ready' ? filterRows(state.rows, filter) : [];
  const groups: { label: string; rows: ActivityRow[] }[] = [];
  for (const row of rows) {
    const day = dayOf(row.at, now);
    const label =
      day === 'today'
        ? t('common.date.today')
        : day === 'yesterday'
          ? t('common.date.yesterday')
          : formatShortDate(row.at, locale);
    const last = groups[groups.length - 1];
    if (last && last.label === label) last.rows.push(row);
    else groups.push({ label, rows: [row] });
  }

  return (
    <Screen testID="statement">
      <BackButton onPress={onBack} />
      <Text variant="title1" accessibilityRole="header">
        {t('home.statement.title')}
      </Text>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space[2] }}>
        {FILTERS.map(([key, label]) => {
          const selected = key === filter;
          return (
            <Pressable
              key={key}
              accessibilityRole="radio"
              accessibilityState={{ checked: selected }}
              onPress={() => onFilter(key)}
              style={{
                minHeight: layout.hitTargetMin,
                justifyContent: 'center',
                paddingHorizontal: space[4],
                borderRadius: radius.pill,
                borderWidth: 1,
                borderColor: selected ? colors.accent : colors.border,
                backgroundColor: selected ? colors.accentBg : colors.surface,
              }}
            >
              <Text variant="label" color={selected ? 'accent' : 'text2'}>
                {t(label)}
              </Text>
            </Pressable>
          );
        })}
      </View>
      {state.kind === 'loading' ? <Loading rows={5} /> : null}
      {state.kind === 'error' ? (
        <View style={{ gap: space[3] }}>
          <Text color="text2" accessibilityRole="alert">
            {t('common.error.load')}
          </Text>
          <Button label={t('common.action.retry')} variant="secondary" onPress={onRetry} />
        </View>
      ) : null}
      {state.kind === 'ready' && rows.length === 0 ? (
        <Text color="text2" testID="statement-empty">
          {t('home.statement.empty')}
        </Text>
      ) : null}
      {groups.map((group) => (
        <View key={group.label} style={{ gap: space[1] }}>
          <SectionTitle>{group.label}</SectionTitle>
          <ActivityList rows={group.rows} hidden={hidden} onOpen={onOpen} showDate={false} />
        </View>
      ))}
    </Screen>
  );
}
