import { act, fireEvent, screen } from '@testing-library/react-native';
import * as Haptics from 'expo-haptics';
import { useState } from 'react';
import { AccessibilityInfo, Animated, Pressable } from 'react-native';

import { DeviceSignalsBuilder } from '../signals/builder';
import { TypingRegistry } from '../signals/cadence';
import { LastSent } from '../signals/lastSent';
import { SignalsProvider, TouchCapture, type SignalServices } from '../signals/SignalsContext';
import { unavailableSensors } from '../signals/sensors';
import { SignalSettings } from '../signals/settings';
import { TouchRecorder } from '../signals/touch';
import { MemoryStore, nodeCrypto, seedOnboarded } from '../test/fakes';
import { renderScreen } from '../test/render';
import { DemoTrigger, haptic, PinPad, Shake, VersionTaps } from '../ui';
import { DemoBanner } from './DemoBanner';
import { DemoPanelScreen, rowText, type DemoPanelScreenProps } from './DemoPanelScreen';

const ROW = {
  key: 'e1',
  time: '14:22:05',
  useCase: 'pix',
  amount: 'R$ 3.500,00',
  outcome: 'manual_review',
  why: 'new_account',
  deadline: '14:52:05',
  scenario: 'pix_burst',
  eventId: '6a1f0000-0000-5000-8000-000000000001',
};

function panelProps(overrides: Partial<DemoPanelScreenProps> = {}): DemoPanelScreenProps {
  return {
    customer: { name: 'Marina', handle: 'marina' },
    directives: true,
    active: null,
    toast: null,
    offline: false,
    signedIn: true,
    burst: null,
    events: [],
    apiUrl: 'http://bank.test',
    onActivate: jest.fn(),
    onOff: jest.fn(),
    onNextCell: jest.fn(),
    onRunBurst: jest.fn(),
    onStopBurst: jest.fn(),
    onOpenEvent: jest.fn(),
    onCopy: jest.fn(),
    onSwitchClient: jest.fn(),
    onReset: jest.fn(),
    onClose: jest.fn(),
    ...overrides,
  };
}

describe('DEMO-01 panel', () => {
  it('a dev tool: header, customer, directives, the 5 ADR scenarios, no score', async () => {
    const props = panelProps();
    await renderScreen(<DemoPanelScreen {...props} />);
    expect(
      screen.getByRole('header', { name: 'Painel de demonstração, não faz parte do banco' }),
    ).toBeTruthy();
    expect(screen.getByText('cliente: Marina (marina)')).toBeTruthy();
    expect(screen.getByText('diretivas do servidor: ligadas')).toBeTruthy();
    expect(screen.getByText('nenhum cenário ativo')).toBeTruthy();
    expect(screen.getAllByRole('radio')).toHaveLength(5);
    for (const id of ['travel', 'new_wifi', 'sim_swap', 'pix_burst', 'new_device']) {
      await fireEvent.press(screen.getByTestId(`scenario-${id}`));
    }
    expect((props.onActivate as jest.Mock).mock.calls.map((c) => c[0])).toEqual([
      'travel',
      'new_wifi',
      'sim_swap',
      'pix_burst',
      'new_device',
    ]);
    // new_wifi and pix_burst only reach the shadow scorer.
    expect(screen.getAllByText('efeito no shadow')).toHaveLength(2);
    expect(screen.getByText('nenhum evento ainda')).toBeTruthy();
    expect(screen.queryByText(/score|reason|LOCATION_MISMATCH/i)).toBeNull();
    await fireEvent.press(screen.getByRole('button', { name: 'Fechar' }));
    expect(props.onClose).toHaveBeenCalled();
  });

  it('travel active: its cell picker and "Desligar"', async () => {
    const props = panelProps({
      active: { id: 'travel', cell: 'manaus' },
      toast: 'cenário ativo: travel → Manaus',
    });
    await renderScreen(<DemoPanelScreen {...props} />);
    expect(screen.getByTestId('demo-active')).toHaveTextContent('cenário ativo: travel');
    expect(screen.getByTestId('demo-toast')).toHaveTextContent('cenário ativo: travel → Manaus');
    expect(screen.getByRole('radio', { name: /^travel/ }).props.accessibilityState).toMatchObject({
      checked: true,
    });
    await fireEvent.press(screen.getByRole('button', { name: 'célula: Manaus' }));
    expect(props.onNextCell).toHaveBeenCalled();
    await fireEvent.press(screen.getByTestId('scenario-travel'));
    expect(props.onActivate).toHaveBeenCalledWith('travel', 'manaus');
    await fireEvent.press(screen.getByRole('button', { name: 'Desligar' }));
    expect(props.onOff).toHaveBeenCalled();
  });

  it('directives off: sim_swap says it has no effect', async () => {
    await renderScreen(<DemoPanelScreen {...panelProps({ directives: false, customer: null })} />);
    expect(screen.getByText('diretivas desligadas: eventos só marcados')).toBeTruthy();
    expect(screen.getByText('sem efeito: diretivas desligadas')).toBeTruthy();
  });

  it('directives unknown: no line', async () => {
    await renderScreen(<DemoPanelScreen {...panelProps({ directives: null })} />);
    expect(screen.queryByText(/diretivas/)).toBeNull();
  });

  it('pix_burst: run, progress, stop; offline disables it', async () => {
    const props = panelProps({ active: { id: 'pix_burst' } });
    const view = await renderScreen(<DemoPanelScreen {...props} />);
    expect(screen.getByText('5 x R$ 700,00, 1 a cada 20 s')).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: 'Rodar' }));
    expect(props.onRunBurst).toHaveBeenCalled();
    await view.rerender(<DemoPanelScreen {...props} burst={{ sent: 3, total: 5 }} />);
    expect(screen.getByTestId('burst-progress')).toHaveTextContent('3/5 enviados');
    await fireEvent.press(screen.getByRole('button', { name: 'Parar' }));
    expect(props.onStopBurst).toHaveBeenCalled();
    await view.rerender(<DemoPanelScreen {...props} offline />);
    expect(screen.getByText('pix_burst precisa de conexão')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Rodar' }).props.accessibilityState).toMatchObject({
      disabled: true,
    });
  });

  it('the log: outcome, category, deadline, scenario, the dashboard link and copy', async () => {
    const props = panelProps({
      events: [
        ROW,
        { ...ROW, key: 'local', eventId: null, scenario: null, why: null, deadline: null },
      ],
    });
    await renderScreen(<DemoPanelScreen {...props} />);
    expect(screen.getAllByText('14:22:05  pix  R$ 3.500,00  manual_review')).toHaveLength(2);
    expect(screen.getByText('new_account · 14:52:05 · pix_burst')).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: 'abrir no dashboard' }));
    expect(props.onOpenEvent).toHaveBeenCalledWith(ROW.eventId);
    await fireEvent.press(screen.getAllByRole('button', { name: 'Copiar' })[0]!);
    expect(props.onCopy).toHaveBeenCalledWith(ROW);
    expect(rowText(ROW)).toBe(
      '14:22:05 · pix · R$ 3.500,00 · manual_review · new_account · 14:52:05 · pix_burst',
    );
  });

  it('tools: switch customer, and reset only after typing RESET', async () => {
    const props = panelProps();
    await renderScreen(<DemoPanelScreen {...props} />);
    expect(screen.getByText('API: http://bank.test')).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: 'Trocar cliente' }));
    expect(props.onSwitchClient).toHaveBeenCalled();
    await fireEvent.press(screen.getByRole('button', { name: 'Resetar app' }));
    const confirm = screen.getByTestId('reset-confirm');
    await fireEvent.press(confirm);
    expect(props.onReset).not.toHaveBeenCalled();
    await fireEvent.changeText(screen.getByTestId('reset-word'), 'RESET');
    await fireEvent.press(screen.getByTestId('reset-confirm'));
    expect(props.onReset).toHaveBeenCalled();
  });
});

describe('DEMO banner and entry points', () => {
  it('the banner names the scenario and opens the panel', async () => {
    const open = jest.fn();
    await renderScreen(<DemoBanner scenario="travel" onPress={open} />);
    expect(screen.getByText('DEMO · travel')).toBeTruthy();
    await fireEvent.press(
      screen.getByRole('button', {
        name: 'Modo demonstração ligado: travel. Toque para abrir o painel.',
      }),
    );
    expect(open).toHaveBeenCalled();
    // A 28 pt strip with a 48 pt touch target.
    expect(screen.getByTestId('demo-banner').props.hitSlop).toEqual({ top: 10, bottom: 10 });
  });

  it('the mark: a 2 s long-press with a warning haptic, and an accessibility action', async () => {
    const open = jest.fn();
    await renderScreen(<DemoTrigger onOpen={open}>{null}</DemoTrigger>);
    const mark = screen.getByTestId('demo-trigger');
    expect(mark.props.accessibilityActions).toEqual([
      { name: 'openDemo', label: 'Abrir painel de demonstração' },
    ]);
    await fireEvent(mark, 'longPress');
    await fireEvent(mark, 'accessibilityAction', { nativeEvent: { actionName: 'activate' } });
    await fireEvent(mark, 'accessibilityAction', { nativeEvent: { actionName: 'openDemo' } });
    expect(open).toHaveBeenCalledTimes(2);
    expect(Haptics.notificationAsync).toHaveBeenCalledWith('warning');
  });

  it('without demo mode the mark has no hidden gesture', async () => {
    await renderScreen(<DemoTrigger>{null}</DemoTrigger>);
    expect(screen.queryByTestId('demo-trigger')).toBeNull();
  });

  it('7 taps on the version within 3 s open the panel', async () => {
    const open = jest.fn();
    let now = 0;
    await renderScreen(<VersionTaps version="0.1.0" onOpenDemo={open} clock={() => now} />);
    const version = screen.getByTestId('version-taps');
    for (let i = 0; i < 6; i++) {
      now += 100;
      await fireEvent.press(version);
    }
    now += 5000; // too slow: starts over
    for (let i = 0; i < 6; i++) {
      now += 100;
      await fireEvent.press(version);
    }
    expect(open).not.toHaveBeenCalled();
    await fireEvent.press(version);
    expect(open).toHaveBeenCalledTimes(1);
    await fireEvent(version, 'accessibilityAction', { nativeEvent: { actionName: 'openDemo' } });
    await fireEvent(version, 'accessibilityAction', { nativeEvent: { actionName: 'other' } });
    expect(open).toHaveBeenCalledTimes(2);
  });

  it('without demo mode the version is plain text', async () => {
    await renderScreen(<VersionTaps version="0.1.0" />);
    expect(screen.getByText('Versão 0.1.0')).toBeTruthy();
    expect(screen.queryByTestId('version-taps')).toBeNull();
  });
});

describe('haptics and the shake', () => {
  afterEach(() => jest.restoreAllMocks());

  it('maps every haptic and never throws', async () => {
    (Haptics.selectionAsync as jest.Mock).mockRejectedValueOnce(new Error('off'));
    for (const kind of ['selection', 'confirm', 'success', 'warning', 'error'] as const)
      haptic(kind);
    expect(Haptics.impactAsync).toHaveBeenCalledWith('medium');
    expect(Haptics.notificationAsync).toHaveBeenCalledWith('success');
    expect(Haptics.notificationAsync).toHaveBeenCalledWith('error');
  });

  it('shakes once per wrong answer with an error haptic', async () => {
    const timing = jest.spyOn(Animated, 'sequence');
    (Haptics.notificationAsync as jest.Mock).mockClear();
    const view = await renderScreen(<Shake trigger={0}>{null}</Shake>);
    expect(Haptics.notificationAsync).not.toHaveBeenCalled();
    await view.rerender(<Shake trigger={1}>{null}</Shake>);
    expect(Haptics.notificationAsync).toHaveBeenCalledWith('error');
    expect(timing).toHaveBeenCalledTimes(1);
  });

  it('reduced motion: the haptic stays, the shake is skipped', async () => {
    jest.spyOn(AccessibilityInfo, 'isReduceMotionEnabled').mockResolvedValue(true);
    const timing = jest.spyOn(Animated, 'sequence');
    function Harness() {
      const [n, setN] = useState(0);
      return (
        <>
          <Pressable
            accessibilityRole="button"
            accessibilityLabel="wrong"
            onPress={() => setN(n + 1)}
          />
          <Shake trigger={n}>{null}</Shake>
        </>
      );
    }
    await renderScreen(<Harness />);
    await act(async () => undefined);
    (Haptics.notificationAsync as jest.Mock).mockClear();
    await fireEvent.press(screen.getByRole('button', { name: 'wrong' }));
    expect(Haptics.notificationAsync).toHaveBeenCalledWith('error');
    expect(timing).not.toHaveBeenCalled();
  });
});

describe('PinPad cadence capture and touch capture', () => {
  async function services(): Promise<SignalServices> {
    const store = new MemoryStore();
    await seedOnboarded(store); // consent given, ONB-12 shown
    const settings = await SignalSettings.load(store);
    let now = 1000;
    const typing = new TypingRegistry();
    const touch = new TouchRecorder();
    const lastSent = new LastSent();
    const clock = () => (now += 150);
    return {
      builder: new DeviceSignalsBuilder({
        clock,
        crypto: nodeCrypto,
        store,
        sensors: unavailableSensors,
        settings,
        typing,
        touch,
        scenario: () => null,
        lastSent,
      }),
      typing,
      touch,
      settings,
      lastSent,
      sensors: unavailableSensors,
      clock,
    };
  }

  it('records when the length changed, never the digits, and commits on completion', async () => {
    const s = await services();
    const done = jest.fn();
    await renderScreen(
      <SignalsProvider value={s}>
        <PinPad onComplete={done} captureCadence="password" />
      </SignalsProvider>,
    );
    for (const key of ['2', '4', 'Apagar', '4', '6', '8']) {
      await fireEvent.press(screen.getByRole('button', { name: key }));
    }
    expect(done).toHaveBeenCalledWith('2468');
    const typing = s.typing.latest('password', 10_000)!;
    expect(typing).toEqual({
      field: 'password',
      sample_size: 5,
      interval_mean_ms: 150,
      interval_stdev_ms: 0,
      pasted: false,
    });
    expect(JSON.stringify(typing)).not.toMatch(/2468|"2"|"4"/);
  });

  it('measures nothing with the rhythm switch off, or without captureCadence', async () => {
    const s = await services();
    await s.settings.setPref('rhythm', false);
    await renderScreen(
      <SignalsProvider value={s}>
        <TouchCapture>
          <PinPad onComplete={jest.fn()} captureCadence="password" />
        </TouchCapture>
      </SignalsProvider>,
    );
    for (const key of ['1', '2', '3', '4'])
      await fireEvent.press(screen.getByRole('button', { name: key }));
    await fireEvent(screen.getByTestId('touch-capture'), 'touchStart', {});
    expect(s.typing.latest('password', 2000)).toBeNull();
    expect(s.touch.snapshot(2000)).toBeNull();
  });

  it('counts taps by time only', async () => {
    const s = await services();
    await renderScreen(
      <SignalsProvider value={s}>
        <TouchCapture>{null}</TouchCapture>
      </SignalsProvider>,
    );
    const area = screen.getByTestId('touch-capture');
    await fireEvent(area, 'touchStart', { nativeEvent: { locationX: 120, locationY: 300 } });
    await fireEvent(area, 'touchStart', { nativeEvent: { locationX: 10, locationY: 30 } });
    expect(s.touch.snapshot(1300)).toEqual({
      tap_count: 2,
      interval_mean_ms: 150,
      interval_stdev_ms: 0,
    });
  });

  it('nothing is counted before the consent and ONB-12', async () => {
    const s = await services();
    const fresh = await SignalSettings.load(new MemoryStore());
    await renderScreen(
      <SignalsProvider value={{ ...s, settings: fresh }}>
        <TouchCapture>
          <PinPad onComplete={jest.fn()} captureCadence="password" />
        </TouchCapture>
      </SignalsProvider>,
    );
    await fireEvent(screen.getByTestId('touch-capture'), 'touchStart', {});
    await fireEvent(screen.getByTestId('touch-capture'), 'touchStart', {});
    for (const key of ['1', '2', '3', '4'])
      await fireEvent.press(screen.getByRole('button', { name: key }));
    expect(s.touch.snapshot(2000)).toBeNull();
    expect(s.typing.latest('password', 10_000)).toBeNull();
  });

  it('outside a provider the capture is a no-op', async () => {
    const done = jest.fn();
    await renderScreen(
      <TouchCapture>
        <PinPad onComplete={done} captureCadence="password" />
      </TouchCapture>,
    );
    await fireEvent(screen.getByTestId('touch-capture'), 'touchStart', {});
    for (const key of ['1', '2', '3', '4'])
      await fireEvent.press(screen.getByRole('button', { name: key }));
    expect(done).toHaveBeenCalledWith('1234');
  });
});
