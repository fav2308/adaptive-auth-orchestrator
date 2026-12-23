/**
 * DEMO-01 wired to the services: the scenario store, the bank's demo endpoints, the Pix burst
 * and the tools (switch customer, new install, reset).
 */
import { useFocusEffect } from '@react-navigation/native';
import type { NativeStackScreenProps } from '@react-navigation/native-stack';
import * as Clipboard from 'expo-clipboard';
import { useCallback, useEffect, useRef, useState } from 'react';
import { AccessibilityInfo, Alert, Linking } from 'react-native';

import type { DemoEvent } from '../api/types';
import { forgetAccount, STORE_KEYS } from '../device/credential';
import { useServices } from '../flow/AppServices';
import { formatBRL } from '../format/money';
import { useI18n } from '../i18n/I18nProvider';
import type { RootStackParamList } from '../navigation/types';
import type { DemoScenario } from '../signals/appSignals';
import { SIGNAL_KEYS } from '../signals/settings';
import { duration } from '../theme';
import { haptic } from '../ui';
import { DemoPanelScreen, rowText, type DemoLogRow } from './DemoPanelScreen';
import {
  bankPixSender,
  BURST_AMOUNT,
  BURST_COUNT,
  BURST_INTERVAL_S,
  PixBurst,
  type BurstResult,
} from './pixBurst';
import { FAR_CELLS, farCell, SCENARIO_KEY, type ActiveScenario, type FarCellId } from './scenarios';

type Props = NativeStackScreenProps<RootStackParamList, 'DemoPanel'>;

function clockTime(at: string | number, locale: string): string {
  return new Date(at).toLocaleTimeString(locale, {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  });
}

export function DemoPanelRoute({ navigation }: Props) {
  const services = useServices();
  const { scenarios, client, flow, pending, store, signals, demo, uuid } = services;
  const { t, locale } = useI18n();
  const [active, setActive] = useState<ActiveScenario | null>(scenarios.current);
  const [toast, setToast] = useState<string | null>(null);
  const [offline, setOffline] = useState(false);
  const [events, setEvents] = useState<DemoLogRow[]>([]);
  const [local, setLocal] = useState<DemoLogRow[]>([]);
  const [burst, setBurst] = useState<{ sent: number; total: number } | null>(null);
  const runner = useRef<PixBurst | null>(null);
  const signedIn = client.session.current !== null;
  const who = signedIn ? pending.current : null;

  useEffect(() => scenarios.subscribe(setActive), [scenarios]);

  const fetchEvents = useCallback(async (): Promise<DemoLogRow[] | null> => {
    if (!client.session.current) return null;
    try {
      const rows = (await client.demoEvents()) ?? [];
      return rows.map((e: DemoEvent): DemoLogRow => ({
        key: e.event_id,
        time: clockTime(e.occurred_at, locale),
        useCase: e.use_case,
        amount: e.amount_brl ? formatBRL(e.amount_brl, locale) : null,
        outcome: e.outcome,
        why: e.why_category,
        deadline: e.review_deadline ? clockTime(e.review_deadline, locale) : null,
        scenario: e.scenario,
        eventId: e.event_id,
      }));
    } catch {
      return null; // the log is a convenience: an error leaves it as it was
    }
  }, [client, locale]);
  const loadEvents = useCallback(
    () => fetchEvents().then((rows) => rows && setEvents(rows)),
    [fetchEvents],
  );

  useEffect(() => {
    fetchEvents().then((rows) => rows && setEvents(rows));
    signals.sensors.network
      .read()
      .then((reading) => setOffline(reading.kind === 'offline'))
      .catch(() => undefined);
    return () => {
      runner.current?.stop();
      signals.touch.reset();
    };
  }, [fetchEvents, signals]);

  // Taps on the panel are not the customer's rhythm: dropped however the panel closes
  // (the close button, a swipe down, Android back).
  useFocusEffect(useCallback(() => () => signals.touch.reset(), [signals]));

  /** A burst stops with its scenario: turned off, or another one turned on. */
  const stopBurst = useCallback(() => {
    runner.current?.stop();
    runner.current = null;
    setBurst(null);
  }, []);

  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(null), duration.toast);
    return () => clearTimeout(timer);
  }, [toast]);

  const applied = (next: ActiveScenario) => {
    haptic('selection');
    const detail =
      next.id === 'travel'
        ? farCell(next.cell).city
        : next.id === 'new_wifi'
          ? (next.wifiHash ?? '')
          : next.id === 'pix_burst'
            ? t('demo.scenario.pix_burst', {
                count: BURST_COUNT,
                amount: formatBRL(BURST_AMOUNT, locale),
                seconds: BURST_INTERVAL_S,
              })
            : t(`demo.scenario.${next.id}`);
    setToast(t('demo.toast', { scenario: next.id, detail }));
    AccessibilityInfo.announceForAccessibility(t('a11y.demo.banner', { scenario: next.id }));
  };

  const newInstall = async () => {
    await scenarios.activate('new_device');
    await flow.signOut();
    // A fresh install id and secret: the bank sees a new install and asks for a binding.
    await store.remove(STORE_KEYS.installId);
    await store.remove(STORE_KEYS.deviceSecret);
    await forgetAccount(store);
    pending.clear();
    services.restart?.('CustomerPicker');
  };

  const activate = async (id: DemoScenario, cell?: FarCellId) => {
    if (id === 'new_device') {
      Alert.alert(t('demo.header'), t('demo.new_device.confirm'), [
        { text: t('common.action.cancel'), style: 'cancel' },
        {
          text: t('common.action.continue'),
          style: 'destructive',
          onPress: () => void newInstall(),
        },
      ]);
      return;
    }
    if (id !== 'pix_burst') stopBurst();
    applied(await scenarios.activate(id, cell));
  };

  const onBurstResult = (result: BurstResult, sent: number, total: number) => {
    setBurst({ sent, total });
    setLocal((rows) => [
      {
        key: `burst-${result.at}-${sent}`,
        time: clockTime(result.at, locale),
        useCase: 'pix',
        amount: formatBRL(result.amount, locale),
        outcome: result.outcome,
        why: null,
        deadline: null,
        scenario: 'pix_burst',
        eventId: null,
      },
      ...rows,
    ]);
  };

  return (
    <DemoPanelScreen
      customer={who ? { name: who.firstName, handle: who.handle } : null}
      directives={typeof demo?.directives === 'boolean' ? demo.directives : null}
      active={active}
      toast={toast}
      offline={offline}
      signedIn={signedIn}
      burst={burst}
      events={[...local, ...events]}
      apiUrl={services.baseUrl}
      onActivate={(id, cell) => void activate(id, cell)}
      onOff={() => {
        stopBurst();
        void scenarios.off();
      }}
      onNextCell={async () => {
        const index = FAR_CELLS.findIndex((c) => c.id === farCell(active?.cell).id);
        const next = FAR_CELLS[(index + 1) % FAR_CELLS.length]!;
        applied(await scenarios.activate('travel', next.id));
      }}
      onRunBurst={() => {
        const run = new PixBurst({
          sender: bankPixSender(client, signals.builder, uuid),
          clock: signals.clock,
          onResult: onBurstResult,
        });
        runner.current = run;
        setBurst({ sent: 0, total: run.total });
        haptic('confirm');
        // Runs in the background (one Pix every 20 s); the panel stays usable.
        void run.run().then(async () => {
          if (runner.current !== run) return;
          runner.current = null;
          setBurst(null);
          await loadEvents();
        });
      }}
      onStopBurst={() => {
        stopBurst();
        void loadEvents();
      }}
      onOpenEvent={(eventId) =>
        void Linking.openURL(
          `${services.dashboardUrl}/decisions/${encodeURIComponent(eventId)}`,
        ).catch(() => undefined)
      }
      onCopy={(row) => void Clipboard.setStringAsync(rowText(row)).catch(() => undefined)}
      onSwitchClient={async () => {
        await flow.signOut();
        await forgetAccount(store);
        pending.clear();
        navigation.reset({ index: 0, routes: [{ name: 'CustomerPicker' }] });
      }}
      onReset={async () => {
        await flow.signOut();
        for (const key of [
          ...Object.values(STORE_KEYS),
          ...Object.values(SIGNAL_KEYS),
          SCENARIO_KEY,
        ]) {
          await store.remove(key);
        }
        pending.clear();
        services.restart?.();
      }}
      onClose={() => navigation.goBack()}
    />
  );
}
