import { useState } from 'react';
import { Pressable, ScrollView, TextInput, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { formatBRL } from '../format/money';
import { useI18n } from '../i18n/I18nProvider';
import type { DemoScenario } from '../signals/appSignals';
import { demo, layout, radius, space, type as typeScale } from '../theme';
import { DemoButton, Mono, Section, Stripes } from './DemoUi';
import { BURST_AMOUNT, BURST_COUNT, BURST_INTERVAL_S } from './pixBurst';
import {
  farCell,
  SCENARIO_IDS,
  SHADOW_ONLY,
  type ActiveScenario,
  type FarCellId,
} from './scenarios';

export interface DemoLogRow {
  key: string;
  time: string;
  useCase: string;
  amount: string | null;
  outcome: string;
  why: string | null;
  deadline: string | null;
  scenario: string | null;
  /** The orchestrator's event id (the dashboard link); null for a local burst line. */
  eventId: string | null;
}

export interface DemoPanelScreenProps {
  customer: { name: string; handle: string } | null;
  /** null: the bank does not say whether directives are on. */
  directives: boolean | null;
  active: ActiveScenario | null;
  toast: string | null;
  offline: boolean;
  signedIn: boolean;
  burst: { sent: number; total: number } | null;
  events: DemoLogRow[];
  apiUrl: string;
  onActivate: (id: DemoScenario, cell?: FarCellId) => void;
  onOff: () => void;
  onNextCell: () => void;
  onRunBurst: () => void;
  onStopBurst: () => void;
  onOpenEvent: (eventId: string) => void;
  onCopy: (row: DemoLogRow) => void;
  onSwitchClient: () => void;
  onReset: () => void;
  onClose: () => void;
}

/** A log row as text for "Copiar": no `app_signals` values, only what the row shows. */
export function rowText(row: DemoLogRow): string {
  return [row.time, row.useCase, row.amount, row.outcome, row.why, row.deadline, row.scenario]
    .filter(Boolean)
    .join(' · ');
}

/**
 * DEMO-01 (demo-panel.md): a developer tool, never the bank. No reason codes and no score: the
 * app never receives them; each log line links to the operator dashboard for the trace.
 */
export function DemoPanelScreen(props: DemoPanelScreenProps) {
  const { t, locale } = useI18n();
  const [confirmReset, setConfirmReset] = useState(false);
  const [resetWord, setResetWord] = useState('');
  const { active, burst } = props;
  const word = t('demo.reset.word');

  const description = (id: DemoScenario): string => {
    switch (id) {
      case 'pix_burst':
        return t('demo.scenario.pix_burst', {
          count: BURST_COUNT,
          amount: formatBRL(BURST_AMOUNT, locale),
          seconds: BURST_INTERVAL_S,
        });
      default:
        return t(`demo.scenario.${id}`);
    }
  };

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: demo.bg }} testID="demo-panel">
      <View
        style={{
          flexDirection: 'row',
          alignItems: 'center',
          backgroundColor: demo.bg,
          borderBottomWidth: 2,
          borderBottomColor: demo.accent,
        }}
      >
        <Stripes width={32} height={layout.hitTargetMin} />
        <View
          accessible
          accessibilityRole="header"
          accessibilityLabel={t('a11y.demo.header')}
          style={{ flex: 1, paddingHorizontal: space[3] }}
        >
          <Mono color="accent">{t('demo.header')}</Mono>
        </View>
        <DemoButton label="✕" accessibilityLabel={t('a11y.common.close')} onPress={props.onClose} />
      </View>
      <ScrollView
        contentContainerStyle={{ padding: layout.screenPadding, gap: space[5] }}
        keyboardShouldPersistTaps="handled"
      >
        <View style={{ gap: space[2] }}>
          {props.customer ? (
            <Mono>
              {t('demo.client', { name: props.customer.name, id: props.customer.handle })}
            </Mono>
          ) : null}
          {props.directives !== null ? (
            <Mono color="muted">
              {t(props.directives ? 'demo.directives.on' : 'demo.directives.off')}
            </Mono>
          ) : null}
          {props.toast ? (
            <Mono color="accent" live testID="demo-toast">
              {props.toast}
            </Mono>
          ) : null}
        </View>

        <Section>
          <View style={{ flexDirection: 'row', alignItems: 'center', gap: space[3] }}>
            <View style={{ flex: 1 }}>
              <Mono color={active ? 'accent' : 'muted'} testID="demo-active">
                {active ? t('demo.active', { scenario: active.id }) : t('demo.none_active')}
              </Mono>
            </View>
            {active ? <DemoButton label={t('demo.off')} onPress={props.onOff} /> : null}
          </View>
        </Section>

        <Section title={t('demo.scenarios.title')}>
          <View accessibilityRole="radiogroup" style={{ gap: space[3] }}>
            {SCENARIO_IDS.map((id) => {
              const on = active?.id === id;
              return (
                <View key={id} style={{ gap: space[2] }}>
                  <Pressable
                    accessibilityRole="radio"
                    accessibilityState={{ checked: on }}
                    accessibilityLabel={`${id}: ${description(id)}`}
                    onPress={() => props.onActivate(id, id === 'travel' ? active?.cell : undefined)}
                    style={{
                      minHeight: layout.hitTargetMin,
                      flexDirection: 'row',
                      alignItems: 'center',
                      gap: space[3],
                      padding: space[3],
                      borderRadius: radius.xs,
                      borderWidth: 1,
                      borderColor: on ? demo.accent : demo.border,
                      backgroundColor: demo.surface,
                    }}
                    testID={`scenario-${id}`}
                  >
                    <Mono color="accent">{on ? '(•)' : '( )'}</Mono>
                    <View style={{ flex: 1, gap: space[1] }}>
                      <Mono>{id}</Mono>
                      <Mono color="muted">{description(id)}</Mono>
                      {SHADOW_ONLY.has(id) ? (
                        <Mono color="muted">{t('demo.log.shadow')}</Mono>
                      ) : null}
                      {id === 'sim_swap' && props.directives === false ? (
                        <Mono color="danger">{t('demo.sim_swap.no_effect')}</Mono>
                      ) : null}
                    </View>
                  </Pressable>
                  {id === 'travel' && on ? (
                    <DemoButton
                      label={t('demo.travel.picker', { city: farCell(active?.cell).city })}
                      onPress={props.onNextCell}
                    />
                  ) : null}
                  {id === 'pix_burst' && on ? (
                    <View style={{ gap: space[2] }}>
                      {burst ? (
                        <>
                          <Mono live testID="burst-progress">
                            {t('demo.burst.progress', { sent: burst.sent, total: burst.total })}
                          </Mono>
                          <DemoButton label={t('demo.burst.stop')} onPress={props.onStopBurst} />
                        </>
                      ) : (
                        <DemoButton
                          label={t('demo.burst.run')}
                          primary
                          disabled={props.offline || !props.signedIn}
                          onPress={props.onRunBurst}
                        />
                      )}
                      {props.offline ? <Mono color="danger">{t('demo.burst.offline')}</Mono> : null}
                    </View>
                  ) : null}
                </View>
              );
            })}
          </View>
        </Section>

        <Section title={t('demo.log.title')}>
          {props.events.length === 0 ? <Mono color="muted">{t('demo.log.empty')}</Mono> : null}
          {props.events.map((row) => (
            <View
              key={row.key}
              style={{
                gap: space[1],
                padding: space[3],
                borderRadius: radius.xs,
                backgroundColor: demo.surface,
              }}
            >
              <Mono>
                {[row.time, row.useCase, row.amount, row.outcome].filter(Boolean).join('  ')}
              </Mono>
              {row.why || row.deadline || row.scenario ? (
                <Mono color="muted">
                  {[row.why, row.deadline, row.scenario].filter(Boolean).join(' · ')}
                </Mono>
              ) : null}
              {row.scenario && SHADOW_ONLY.has(row.scenario) ? (
                <Mono color="accent">{t('demo.log.shadow')}</Mono>
              ) : null}
              <View style={{ flexDirection: 'row', gap: space[3] }}>
                {row.eventId ? (
                  <DemoButton
                    label="↗"
                    accessibilityLabel={t('demo.log.open')}
                    onPress={() => props.onOpenEvent(row.eventId!)}
                  />
                ) : null}
                <DemoButton label={t('demo.log.copy')} onPress={() => props.onCopy(row)} />
              </View>
            </View>
          ))}
        </Section>

        <Section title={t('demo.tools.env')}>
          <Mono color="muted">{t('demo.env.api', { url: props.apiUrl })}</Mono>
          <DemoButton label={t('demo.tools.client')} onPress={props.onSwitchClient} />
          <DemoButton
            label={t('demo.tools.reset')}
            onPress={() => setConfirmReset(!confirmReset)}
          />
          {confirmReset ? (
            <View style={{ gap: space[3] }}>
              <Mono>{t('demo.reset.confirm')}</Mono>
              <TextInput
                accessibilityLabel={t('demo.reset.confirm')}
                value={resetWord}
                onChangeText={setResetWord}
                autoCapitalize="characters"
                autoCorrect={false}
                style={{
                  minHeight: layout.hitTargetMin,
                  borderWidth: 1,
                  borderColor: demo.accent,
                  borderRadius: radius.xs,
                  color: demo.text,
                  paddingHorizontal: space[3],
                  fontFamily: typeScale.mono!.fontFamily,
                }}
                testID="reset-word"
              />
              <DemoButton
                label={t('demo.tools.reset')}
                primary
                disabled={resetWord.trim() !== word}
                onPress={props.onReset}
                testID="reset-confirm"
              />
            </View>
          ) : null}
        </Section>
      </ScrollView>
    </SafeAreaView>
  );
}
