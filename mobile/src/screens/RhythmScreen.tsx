import { useState } from 'react';
import { TextInput, View } from 'react-native';

import { useI18n } from '../i18n/I18nProvider';
import { CadenceRecorder } from '../signals/cadence';
import { layout, radius, space, type as typeScale, useTheme } from '../theme';
import { Button, Icon, Screen, Switch, Text } from '../ui';

export interface RhythmScreenProps {
  enabled: boolean;
  onToggle: (on: boolean) => void;
  onContinue: () => void;
  clock?: () => number;
}

/**
 * ONB-12: behavioural signals need no OS permission, so they are explained before use. The
 * "Veja na prática" field shows live exactly what `typing.*` would carry; what is typed there
 * stays in this screen's memory, is shown back crossed out and is never sent.
 */
export function RhythmScreen({
  enabled,
  onToggle,
  onContinue,
  clock = Date.now,
}: RhythmScreenProps) {
  const { t } = useI18n();
  const { colors } = useTheme();
  const [recorder] = useState(() => new CadenceRecorder());
  const [text, setText] = useState('');
  // What `typing.*` would carry now (recomputed on each change; the text stays here).
  const [shown, setShown] = useState({ snapshot: recorder.snapshot('password'), pasted: false });
  const { snapshot } = shown;
  return (
    <Screen
      testID="permission-rhythm"
      footer={<Button label={t('common.action.continue')} onPress={onContinue} />}
    >
      <Icon name="wave" size={layout.iconSize.xl} />
      <Text variant="title2" accessibilityRole="header">
        {t('onb.rhythm.title')}
      </Text>
      <Text>{t('onb.rhythm.body')}</Text>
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
        <Text variant="bodyStrong">{t('onb.rhythm.try')}</Text>
        <TextInput
          accessibilityLabel={t('onb.rhythm.try_label')}
          placeholder={t('onb.rhythm.try_label')}
          placeholderTextColor={colors.muted}
          value={text}
          onChangeText={(next) => {
            recorder.change(text.length, next.length, clock());
            setText(next);
            setShown({ snapshot: recorder.snapshot('password'), pasted: recorder.pasted });
          }}
          autoCorrect={false}
          autoComplete="off"
          style={{
            minHeight: layout.inputHeight,
            borderColor: colors.borderStrong,
            borderWidth: 1,
            borderRadius: radius.sm,
            paddingHorizontal: space[4],
            color: colors.text,
            fontFamily: typeScale.body!.fontFamily,
            fontSize: typeScale.body!.fontSize,
          }}
          testID="rhythm-try"
        />
        {text ? (
          <Text color="muted" style={{ textDecorationLine: 'line-through' }} testID="rhythm-echo">
            {text}
          </Text>
        ) : null}
        <Text variant="mono" accessibilityLiveRegion="polite" testID="rhythm-kept">
          {t('onb.rhythm.kept', {
            count: snapshot?.sample_size ?? 0,
            mean: snapshot?.interval_mean_ms ?? 0,
            stdev: snapshot?.interval_stdev_ms ?? 0,
            pasted: t(shown.pasted ? 'onb.rhythm.pasted_yes' : 'onb.rhythm.pasted_no'),
          })}
        </Text>
        <Text variant="footnote" color="text2">
          {t('onb.rhythm.not_kept')}
        </Text>
      </View>
      <Switch label={t('onb.rhythm.switch')} value={enabled} onValueChange={onToggle} />
      <Text variant="footnote" color="text2">
        {t('onb.rhythm.legal')}
      </Text>
    </Screen>
  );
}
