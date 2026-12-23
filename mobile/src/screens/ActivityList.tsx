import { Pressable, View } from 'react-native';

import { formatShortDate, formatTime } from '../format/date';
import { formatBRL, HIDDEN_MONEY } from '../format/money';
import type { CopyKey } from '../i18n';
import { useI18n } from '../i18n/I18nProvider';
import type { ActivityRow, RowStatus } from '../pix/activity';
import { layout, radius, space, useTheme } from '../theme';
import { Icon, Pill, Text, type PillVariant } from '../ui';

const PILLS: Record<Exclude<RowStatus, 'done'>, [CopyKey, PillVariant]> = {
  review: ['home.statement.status.review', 'warning'],
  not_sent: ['home.statement.status.not_sent', 'danger'],
  confirming: ['home.statement.status.confirming', 'neutral'],
};

/**
 * `ListItem.transaction` (components.md §4): the direction is an arrow **and** words, the
 * amount is signed, the status a pill when it is not plain done. One focusable row each.
 */
export function ActivityList({
  rows,
  hidden,
  onOpen,
  showDate = false,
}: {
  rows: readonly ActivityRow[];
  hidden: boolean;
  onOpen: (row: ActivityRow) => void;
  showDate?: boolean;
}) {
  const { colors } = useTheme();
  const { t, locale } = useI18n();
  return (
    <View testID="activity">
      {rows.map((row) => {
        const amount = formatBRL(row.amount.replace(/^-/, ''), locale);
        const title =
          row.kind === 'credit'
            ? t('home.actions.loan')
            : t('home.activity.pix_to', { name: row.name ?? '' });
        const time = showDate
          ? `${formatShortDate(row.at, locale)} ${formatTime(row.at, locale)}`
          : formatTime(row.at, locale);
        const pill = row.status === 'done' ? null : PILLS[row.status];
        const label = [
          t(row.direction === 'out' ? 'a11y.home.tx_out' : 'a11y.home.tx_in', {
            amount: hidden ? t('home.balance.hidden') : amount,
            name: row.kind === 'credit' ? t('home.actions.loan') : (row.name ?? ''),
            time,
          }),
          pill ? t(pill[0]) : null,
        ]
          .filter(Boolean)
          .join(', ');
        return (
          <Pressable
            key={row.id}
            accessibilityRole="button"
            accessibilityLabel={label}
            onPress={() => onOpen(row)}
            testID={`row-${row.id}`}
            style={({ pressed }) => ({
              minHeight: layout.listItemMinHeight,
              flexDirection: 'row',
              alignItems: 'center',
              gap: space[4],
              paddingVertical: space[3],
              borderRadius: radius.sm,
              backgroundColor: pressed ? colors.surface2 : 'transparent',
            })}
          >
            <Icon
              name={row.direction === 'out' ? 'arrowOut' : 'arrowIn'}
              color={row.direction === 'out' ? 'text2' : 'ok'}
            />
            <View style={{ flex: 1, gap: space[1] }}>
              <Text variant="bodyStrong">{title}</Text>
              <Text variant="footnote" color="muted">
                {time}
              </Text>
              {pill ? <Pill label={t(pill[0])} variant={pill[1]} /> : null}
            </View>
            <Text variant="amountM" color={row.direction === 'in' ? 'ok' : 'text'}>
              {hidden ? HIDDEN_MONEY : `${row.direction === 'out' ? '-' : '+'} ${amount}`}
            </Text>
          </Pressable>
        );
      })}
    </View>
  );
}
