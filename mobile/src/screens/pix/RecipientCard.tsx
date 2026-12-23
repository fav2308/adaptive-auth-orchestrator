import { View } from 'react-native';

import type { Recipient } from '../../api/types';
import { useI18n } from '../../i18n/I18nProvider';
import { layout, radius, space, useTheme } from '../../theme';
import { Card, Text } from '../../ui';
import { initials } from './PixHubScreen';
import { KEY_TYPE_COPY } from './PixKeyScreen';

/** The last digits of a masked value, for "terminada em" labels. */
export function lastDigits(masked: string): string {
  const digits = masked.replace(/\D/g, '');
  return digits.slice(-4);
}

/**
 * `RecipientCard`: initials, the name as the (simulated) DICT shows it, the masked document,
 * the SYNTHETIC bank and the masked key. Screen readers hear "CPF terminado em ...".
 */
export function RecipientCard({ recipient }: { recipient: Recipient }) {
  const { colors } = useTheme();
  const { t } = useI18n();
  const keyType = t(KEY_TYPE_COPY[recipient.key_type]);
  return (
    <Card testID="recipient-card">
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
            {initials(recipient.name)}
          </Text>
        </View>
        <Text variant="title3" style={{ flex: 1 }}>
          {recipient.name}
        </Text>
      </View>
      <View
        accessible
        accessibilityLabel={t('a11y.common.cpf_masked', {
          last_digits: lastDigits(recipient.masked_document),
        })}
      >
        <Text color="text2">{`${t('common.field.cpf')}  ${recipient.masked_document}`}</Text>
      </View>
      <Text color="text2">{`${t('pix.recipient.bank')}  ${recipient.bank}`}</Text>
      <View
        accessible
        accessibilityLabel={t('a11y.common.key_masked', {
          key_type: keyType,
          last_digits: lastDigits(recipient.masked_key),
        })}
      >
        <Text color="text2">{`${t('pix.recipient.key')}  ${keyType} ${recipient.masked_key}`}</Text>
      </View>
    </Card>
  );
}
