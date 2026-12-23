import { useState } from 'react';
import { TextInput, View } from 'react-native';

import type { ErrorCopy } from '../../api/errors';
import type { CopyKey } from '../../i18n';
import { useI18n } from '../../i18n/I18nProvider';
import { checkKey, invalidTypeOf, type DetectedKeyType } from '../../pix/keys';
import { fontFamily, layout, radius, space, type as typeScale, useTheme } from '../../theme';
import { Banner, Button, CloseButton, Pill, Screen, Skeleton, Text } from '../../ui';

export type KeyLookupState =
  | { kind: 'idle' }
  | { kind: 'looking' }
  | { kind: 'not_found' }
  | { kind: 'error'; error: ErrorCopy };

export const KEY_TYPE_COPY: Record<DetectedKeyType, CopyKey> = {
  cpf: 'pix.key.type.cpf',
  cnpj: 'pix.key.type.cnpj',
  phone: 'pix.key.type.phone',
  email: 'pix.key.type.email',
  random: 'pix.key.type.random',
};

const INVALID_COPY: Record<DetectedKeyType, CopyKey> = {
  cpf: 'pix.key.invalid.cpf',
  cnpj: 'pix.key.invalid.cnpj',
  phone: 'pix.key.invalid.phone',
  email: 'pix.key.invalid.email',
  random: 'pix.key.invalid.random',
};

/**
 * PIX-02: one field that detects the key type as it is typed, a paste button that reads the
 * clipboard only when tapped, and the lookup. The key is never measured (`typing.field` is
 * only `password` and `pix_amount`).
 */
export function PixKeyScreen({
  lookup,
  onLookup,
  onPaste,
  onClose,
}: {
  lookup: KeyLookupState;
  onLookup: (normalizedKey: string) => void;
  onPaste: () => Promise<string | null>;
  onClose: () => void;
}) {
  const { colors } = useTheme();
  const { t } = useI18n();
  const [value, setValue] = useState('');
  const [tried, setTried] = useState(false);
  const check = checkKey(value);
  const detected = check.kind === 'valid' || check.kind === 'invalid' ? check.type : null;
  const invalid = tried && check.kind !== 'valid' && check.kind !== 'empty';
  const looking = lookup.kind === 'looking';

  const submit = () => {
    setTried(true);
    if (check.kind !== 'valid') return;
    // The bank has no CNPJ keys: it is recognised, and answered as not found.
    onLookup(check.normalized);
  };

  return (
    <Screen
      testID="pix-key"
      footer={
        <Button
          label={t('common.action.continue')}
          onPress={submit}
          disabled={check.kind === 'empty'}
          loading={looking}
        />
      }
    >
      <CloseButton onPress={onClose} disabled={looking} />
      <Text variant="title1" accessibilityRole="header">
        {t('pix.key.title')}
      </Text>
      <View style={{ gap: space[2] }}>
        <Text variant="label" nativeID="pix-key-label">
          {t('pix.key.placeholder_label')}
        </Text>
        <View style={{ flexDirection: 'row', gap: space[2], alignItems: 'center' }}>
          <TextInput
            value={value}
            onChangeText={(text) => {
              setValue(text);
              setTried(false);
            }}
            onSubmitEditing={submit}
            autoCapitalize="none"
            autoCorrect={false}
            autoComplete="off"
            editable={!looking}
            accessibilityLabel={t('pix.key.placeholder_label')}
            accessibilityLabelledBy="pix-key-label"
            testID="pix-key-input"
            maxFontSizeMultiplier={typeScale.body!.maxFontSizeMultiplier}
            style={{
              flex: 1,
              minHeight: layout.inputHeight,
              borderWidth: invalid ? 2 : 1,
              borderColor: invalid ? colors.danger : colors.borderStrong,
              borderRadius: radius.sm,
              paddingHorizontal: space[4],
              fontFamily: fontFamily.regular,
              fontSize: typeScale.body!.fontSize,
              color: colors.text,
              backgroundColor: colors.surface,
            }}
          />
          <Button
            label={t('pix.key.paste')}
            variant="secondary"
            disabled={looking}
            onPress={async () => {
              const pasted = await onPaste();
              if (pasted) {
                setValue(pasted.trim());
                setTried(false);
              }
            }}
          />
        </View>
        {detected ? (
          <View
            accessibilityLiveRegion="polite"
            accessible
            accessibilityLabel={t('a11y.pix.key_detected', {
              key_type: t(KEY_TYPE_COPY[detected]),
            })}
          >
            <Pill
              variant="info"
              label={t('pix.key.detected', { key_type: t(KEY_TYPE_COPY[detected]) })}
            />
          </View>
        ) : null}
        {invalid ? (
          <Text color="danger" accessibilityLiveRegion="polite" testID="pix-key-invalid">
            {t(INVALID_COPY[invalidTypeOf(check)])}
          </Text>
        ) : null}
      </View>
      {looking ? (
        <View accessible accessibilityLabel={t('a11y.common.loading')} style={{ gap: space[2] }}>
          <Skeleton height={layout.listItemMinHeight} />
        </View>
      ) : null}
      {lookup.kind === 'not_found' ? (
        <Banner variant="warning" title={t('pix.key.not_found')} alert />
      ) : null}
      {lookup.kind === 'error' ? (
        <Banner
          variant={lookup.error.title === 'common.offline.banner' ? 'offline' : 'danger'}
          title={t(
            lookup.error.title === 'common.offline.banner'
              ? 'common.offline.banner'
              : 'pix.key.lookup_error',
          )}
          alert
        />
      ) : null}
    </Screen>
  );
}
