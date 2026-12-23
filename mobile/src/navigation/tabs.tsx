/**
 * The signed-in app: the tab bar (Início, Pix, Segurança, Você; README navigation map) and the
 * Security center's read routes. Flows (Pix, statement, security details) are pushed on the
 * root stack above the tabs, so a flow is full screen and back returns to the tab.
 */
import { useFocusEffect } from '@react-navigation/native';
import type { NativeStackScreenProps } from '@react-navigation/native-stack';
import { useCallback, useEffect, useState, type ReactNode } from 'react';
import { BackHandler, Platform, View } from 'react-native';

import type { BankClient } from '../api/client';
import { BankApiError } from '../api/errors';
import type { Devices, LoginLine, PixLimits } from '../api/types';
import { appVersion } from '../config';
import { forgetAccount, STORE_KEYS } from '../device/credential';
import { useServices } from '../flow/AppServices';
import { useI18n } from '../i18n/I18nProvider';
import { activityRows, heldPix, protectionState, type Protection } from '../pix/activity';
import { HomeScreen, type ActivityState, type BalanceState } from '../screens/HomeScreen';
import { PixHubScreen } from '../screens/pix/PixHubScreen';
import {
  DevicesScreen,
  LimitsScreen,
  LoginsScreen,
  SecurityHubScreen,
  thisPhoneLabel,
  type Load,
} from '../screens/security/SecurityScreens';
import { YouScreen } from '../screens/YouScreen';
import { useSignalSettings } from '../signals/SignalsContext';
import { useTheme } from '../theme';
import { TabBar, type TabItem } from '../ui';
import { openRow, useStartPix } from './pixRoutes';
import type { RootStackParamList, TabName } from './types';

type Props<K extends keyof RootStackParamList> = NativeStackScreenProps<RootStackParamList, K>;
type Nav = Props<'Home'>['navigation'];

function isOffline(error: unknown): boolean {
  return error instanceof BankApiError && (error.kind === 'network' || error.kind === 'timeout');
}

/** Loads a read while the screen is focused, and again on `reload()`. */
function useRead<T>(read: (client: BankClient) => Promise<T>) {
  const { client } = useServices();
  const [state, setState] = useState<Load<T>>({ kind: 'loading' });
  const [round, setRound] = useState(0);
  useFocusEffect(
    useCallback(() => {
      let alive = true;
      read(client)
        .then((value): Load<T> => ({ kind: 'ready', value }))
        .catch((): Load<T> => ({ kind: 'error' }))
        .then((next) => alive && setState(next));
      return () => {
        alive = false;
      };
      // eslint-disable-next-line react-hooks/exhaustive-deps -- `read` is a stable module function
    }, [client, round]),
  );
  const reload = useCallback(() => {
    setState({ kind: 'loading' });
    setRound((n) => n + 1);
  }, []);
  return [state, reload] as const;
}

const readDevices = (c: BankClient) => c.devices();
const readLogins = (c: BankClient) => c.logins();
const readLimits = (c: BankClient) => c.pixLimits();

/** The ProtectedCard state: location on and allowed, rhythm on, no other phone trusted lately. */
function useProtection(devices: Devices | null): Protection {
  const { signals } = useServices();
  const settings = useSignalSettings();
  const [granted, setGranted] = useState(false);
  useFocusEffect(
    useCallback(() => {
      let alive = true;
      signals.sensors.location
        .permission()
        .then((p) => alive && setGranted(p.status === 'granted'))
        .catch(() => alive && setGranted(false));
      return () => {
        alive = false;
      };
    }, [signals]),
  );
  const prefs = settings?.prefs;
  return protectionState({
    location: Boolean(prefs?.geo) && granted,
    rhythm: Boolean(prefs?.rhythm),
    devices,
    now: signals.clock(),
  });
}

function HomeTab({ navigation, onTab }: { navigation: Nav; onTab: (tab: TabName) => void }) {
  const { client, store, pending, signals } = useServices();
  const startPix = useStartPix(navigation);
  const [firstName] = useState(() => pending.current?.firstName ?? '');
  const [balance, setBalance] = useState<BalanceState>({ kind: 'loading' });
  const [activity, setActivity] = useState<ActivityState>({ kind: 'loading' });
  const [devices, setDevices] = useState<Devices | null>(null);
  const [hidden, setHidden] = useState(false);
  const [offline, setOffline] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [round, setRound] = useState(0);
  const protection = useProtection(devices);

  // Every focus reads again: the balance after a Pix, a released hold (home.md).
  useFocusEffect(
    useCallback(() => {
      let alive = true;
      const me = client.me().then(
        (m) => {
          if (!alive) return;
          setBalance({ kind: 'ready', balance: m.balance_brl, updatedAt: signals.clock() });
          setOffline(false);
        },
        (error: unknown) => {
          if (!alive) return;
          const cut = isOffline(error);
          setOffline(cut);
          // Offline keeps the last balance on screen with its time (home.md, offline).
          setBalance((prev) => (cut && prev.kind === 'ready' ? prev : { kind: 'error' }));
        },
      );
      const statement = client.statement().then(
        (s) => alive && setActivity({ kind: 'ready', rows: activityRows(s), held: heldPix(s) }),
        () => alive && setActivity((prev) => (prev.kind === 'ready' ? prev : { kind: 'error' })),
      );
      client
        .devices()
        .then((d) => alive && setDevices(d))
        .catch(() => undefined);
      void Promise.allSettled([me, statement]).then(() => alive && setRefreshing(false));
      return () => {
        alive = false;
      };
      // eslint-disable-next-line react-hooks/exhaustive-deps -- `round` asks for a new read
    }, [client, signals, round]),
  );

  useEffect(() => {
    void store.get(STORE_KEYS.balanceHidden).then((v) => setHidden(v === '1'));
  }, [store]);

  const reload = () => setRound((n) => n + 1);
  return (
    <HomeScreen
      firstName={firstName}
      balance={balance}
      activity={activity}
      hidden={hidden}
      protection={protection}
      offline={offline}
      refreshing={refreshing}
      onRefresh={() => {
        setRefreshing(true);
        reload();
      }}
      onRetry={() => {
        setBalance({ kind: 'loading' });
        reload();
      }}
      onToggleHidden={() => {
        const next = !hidden;
        setHidden(next);
        void store.set(STORE_KEYS.balanceHidden, next ? '1' : '0');
      }}
      onPix={startPix}
      onStatement={() => navigation.navigate('Statement')}
      onOpenRow={(row) => openRow(navigation, row)}
      onOpenHeld={(operation) => navigation.navigate('PixHeld', { operation, why: null })}
      onProtected={() => onTab('security')}
      // Credit is not built in this step: every product opens "Em breve" (showcase.md).
      onShowcase={() => navigation.navigate('ComingSoon')}
    />
  );
}

function PixTab({ navigation }: { navigation: Nav }) {
  const { pix, signals } = useServices();
  const startPix = useStartPix(navigation);
  const [recents, setRecents] = useState(pix.recents);
  useFocusEffect(useCallback(() => setRecents(pix.recents), [pix]));
  return (
    <PixHubScreen
      recents={recents}
      onSend={startPix}
      onShowcase={() => navigation.navigate('ComingSoon')}
      onLimits={() => navigation.navigate('SecLimits')}
      onRecent={(recent) => {
        pix.start();
        signals.touch.reset();
        pix.choose(recent.key, recent.recipient);
        navigation.navigate('PixRecipient', { firstTime: false });
      }}
    />
  );
}

function SecurityTab({ navigation }: { navigation: Nav }) {
  const [devices] = useRead(readDevices);
  const protection = useProtection(devices.kind === 'ready' ? devices.value : null);
  return (
    <SecurityHubScreen
      protection={protection}
      trustedCount={devices.kind === 'ready' ? devices.value.trusted.length : null}
      onReport={() => navigation.navigate('ComingSoon')}
      onDevices={() => navigation.navigate('SecDevices')}
      onLogins={() => navigation.navigate('SecLogins')}
      onLimits={() => navigation.navigate('SecLimits')}
      onSignals={() => navigation.navigate('Signals')}
      onSoon={() => navigation.navigate('ComingSoon')}
    />
  );
}

function YouTab({ navigation, onTab }: { navigation: Nav; onTab: (tab: TabName) => void }) {
  const { flow, store, pending, prefs, demoEnabled } = useServices();
  const { locale } = useI18n();
  const [me] = useRead((c) => c.me());
  const [current, setCurrent] = useState(prefs.current);
  useEffect(() => prefs.subscribe(setCurrent), [prefs]);
  const fallback = pending.current?.firstName ?? '';
  const name = me.kind === 'ready' ? me.value.name || me.value.first_name || fallback : fallback;
  return (
    <YouScreen
      name={name}
      account={me.kind === 'ready' ? (me.value.account_number ?? null) : null}
      theme={current.theme}
      locale={locale}
      version={appVersion()}
      onTheme={(theme) => void prefs.setTheme(theme)}
      onLocale={(next) => void prefs.setLocale(next)}
      onSecurity={() => onTab('security')}
      onSoon={() => navigation.navigate('ComingSoon')}
      onOpenDemo={demoEnabled ? () => navigation.navigate('DemoPanel') : undefined}
      onSignOut={async () => {
        await flow.signOut();
        await forgetAccount(store);
        pending.clear();
        navigation.reset({ index: 0, routes: [{ name: 'Welcome' }] });
      }}
    />
  );
}

/** HOME-01 and its siblings: the tab container, the `Home` route of the root stack. */
export function HomeRoute({ navigation, route }: Props<'Home'>) {
  const { colors } = useTheme();
  const { t } = useI18n();
  const tab: TabName = route.params?.tab ?? 'home';
  const select = useCallback((next: TabName) => navigation.setParams({ tab: next }), [navigation]);
  // A visited tab stays mounted (hidden), like a native tab bar: its last reads stay on
  // screen offline, and coming back does not flash a loading state.
  const [visited, setVisited] = useState<ReadonlySet<TabName>>(() => new Set([tab]));
  if (!visited.has(tab)) setVisited(new Set([...visited, tab]));
  const pane = (name: TabName, node: ReactNode) =>
    visited.has(name) ? (
      <View key={name} style={{ flex: 1, display: tab === name ? 'flex' : 'none' }}>
        {node}
      </View>
    ) : null;

  // Android back on another tab goes to Início first (then leaves the app as usual).
  useFocusEffect(
    useCallback(() => {
      if (Platform.OS !== 'android' || tab === 'home') return;
      const sub = BackHandler.addEventListener('hardwareBackPress', () => {
        select('home');
        return true;
      });
      return () => sub.remove();
    }, [tab, select]),
  );

  const items: TabItem<TabName>[] = [
    { key: 'home', label: t('common.tab.home'), icon: 'home' },
    { key: 'pix', label: t('common.tab.pix'), icon: 'exchange' },
    { key: 'security', label: t('common.tab.security'), icon: 'shield' },
    { key: 'you', label: t('common.tab.you'), icon: 'user' },
  ];
  return (
    <View style={{ flex: 1, backgroundColor: colors.bg }}>
      <View style={{ flex: 1 }}>
        {pane('home', <HomeTab navigation={navigation} onTab={select} />)}
        {pane('pix', <PixTab navigation={navigation} />)}
        {pane('security', <SecurityTab navigation={navigation} />)}
        {pane('you', <YouTab navigation={navigation} onTab={select} />)}
      </View>
      <TabBar items={items} selected={tab} onSelect={select} />
    </View>
  );
}

export function SecDevicesRoute({ navigation }: Props<'SecDevices'>) {
  const { signals } = useServices();
  const [state, reload] = useRead(readDevices);
  const [osMajor, setOsMajor] = useState<number | null>(null);
  useEffect(() => {
    signals.sensors.device
      .read()
      .then((d) => {
        const major = Number.parseInt(d.osVersion ?? '', 10);
        setOsMajor(Number.isFinite(major) ? major : null);
      })
      .catch(() => setOsMajor(null));
  }, [signals]);
  return (
    <DevicesScreen
      state={state as Load<Devices>}
      thisLabel={thisPhoneLabel(Platform.OS, osMajor)}
      onRetry={reload}
      onBack={() => navigation.goBack()}
      onUntrust={() => navigation.navigate('ComingSoon')}
    />
  );
}

export function SecLoginsRoute({ navigation }: Props<'SecLogins'>) {
  const [state, reload] = useRead(readLogins);
  return (
    <LoginsScreen
      state={state as Load<LoginLine[]>}
      onRetry={reload}
      onBack={() => navigation.goBack()}
      onNotMe={() => navigation.navigate('ComingSoon')}
    />
  );
}

export function SecLimitsRoute({ navigation }: Props<'SecLimits'>) {
  const [state, reload] = useRead(readLimits);
  return (
    <LimitsScreen
      state={state as Load<PixLimits>}
      onRetry={reload}
      onBack={() => navigation.goBack()}
      onAdjust={() => navigation.navigate('ComingSoon')}
    />
  );
}
