import { fireEvent, screen } from '@testing-library/react-native';

import type { AppSignalsV1 } from '../signals/appSignals';
import { renderScreen } from '../test/render';
import { LocationPermissionScreen } from './LocationPermissionScreen';
import { PrivacyScreen } from './PrivacyScreen';
import { RhythmScreen } from './RhythmScreen';
import { SignalsScreen } from './SignalsScreen';

const FULL: AppSignalsV1 = {
  schema_version: 'app-signals-v1',
  source: 'device',
  collected_at: '2026-12-23T12:00:00.000Z',
  typing: {
    field: 'password',
    sample_size: 3,
    interval_mean_ms: 182,
    interval_stdev_ms: 40,
    pasted: false,
  },
  touch: { tap_count: 14, interval_mean_ms: 300, interval_stdev_ms: 80 },
  geo: { geohash: '7nqhr', permission: 'granted' },
  network: { kind: 'wifi', wifi_hash: 'a3f90000000e21ff' },
  device: {
    platform: 'android',
    os_major: 15,
    physical: true,
    rooted: false,
    app_version: '0.1.0',
  },
};

describe('ONB-02 privacy and consent', () => {
  it('says what is read, what leaves, what for and for how long; needs the checkbox', async () => {
    const accept = jest.fn();
    const notice = jest.fn();
    const terms = jest.fn();
    await renderScreen(
      <PrivacyScreen onAccept={accept} onOpenNotice={notice} onOpenTerms={terms} />,
    );
    expect(
      screen.getByRole('header', { name: 'Antes de começar: o que lemos do seu celular' }),
    ).toBeTruthy();
    expect(
      screen.getByText(
        'Por quanto tempo: guardamos esses resumos por até 90 dias sem uso. Depois disso, eles são apagados.',
      ),
    ).toBeTruthy();
    expect(
      screen.getByText('A rede que você usa, como um código embaralhado, nunca o nome'),
    ).toBeTruthy();

    await fireEvent.press(screen.getByRole('button', { name: 'Continuar' }));
    expect(accept).not.toHaveBeenCalled();
    expect(screen.getByRole('alert')).toBeTruthy();

    await fireEvent.press(screen.getByRole('button', { name: 'Aviso de privacidade' }));
    await fireEvent.press(screen.getByRole('button', { name: 'Termos de uso' }));
    expect(notice).toHaveBeenCalled();
    expect(terms).toHaveBeenCalled();

    const box = screen.getByRole('checkbox', {
      name: 'Li e aceito os Termos e o Aviso de privacidade',
    });
    await fireEvent.press(box);
    expect(box.props.accessibilityState).toMatchObject({ checked: true });
    expect(screen.queryByText('Marque para continuar')).toBeNull();
    await fireEvent.press(screen.getByRole('button', { name: 'Continuar' }));
    expect(accept).toHaveBeenCalled();
  });

  it('reads in en-US too', async () => {
    await renderScreen(
      <PrivacyScreen onAccept={jest.fn()} onOpenNotice={jest.fn()} onOpenTerms={jest.fn()} />,
      { locale: 'en-US', theme: 'dark' },
    );
    expect(screen.getByRole('checkbox')).toBeTruthy();
  });
});

describe('ONB-11 location explainer', () => {
  it('explains before the OS dialog, and "not now" is always there', async () => {
    const allow = jest.fn();
    const notNow = jest.fn();
    await renderScreen(
      <LocationPermissionScreen
        state="idle"
        onAllow={allow}
        onNotNow={notNow}
        onContinue={jest.fn()}
      />,
    );
    expect(screen.getByRole('header', { name: 'Reconhecer seus lugares de sempre' })).toBeTruthy();
    expect(
      screen.getByText('Só uma área aproximada, de cerca de 5 km. Nunca o endereço nem a cidade'),
    ).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: 'Permitir localização' }));
    await fireEvent.press(screen.getByRole('button', { name: 'Agora não' }));
    expect(allow).toHaveBeenCalled();
    expect(notNow).toHaveBeenCalled();
  });

  it.each([
    ['granted', 'Pronto. Localização ativada.'],
    ['denied', 'Tudo bem. Talvez peçamos mais confirmações. Você pode ativar depois em Segurança.'],
  ] as const)('%s: a quiet note and continue', async (state, note) => {
    const next = jest.fn();
    await renderScreen(
      <LocationPermissionScreen
        state={state}
        onAllow={jest.fn()}
        onNotNow={jest.fn()}
        onContinue={next}
      />,
    );
    expect(screen.getByText(note)).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Permitir localização' })).toBeNull();
    await fireEvent.press(screen.getByRole('button', { name: 'Continuar' }));
    expect(next).toHaveBeenCalled();
  });

  it('asking shows progress', async () => {
    await renderScreen(
      <LocationPermissionScreen
        state="asking"
        onAllow={jest.fn()}
        onNotNow={jest.fn()}
        onContinue={jest.fn()}
      />,
    );
    expect(
      screen.getByRole('button', { name: 'Agora não' }).props.accessibilityState,
    ).toMatchObject({
      disabled: true,
    });
  });
});

describe('ONB-12 typing and touch rhythm', () => {
  it('shows live what typing.* would carry, and crosses out the text', async () => {
    let now = 0;
    const toggle = jest.fn();
    await renderScreen(
      <RhythmScreen enabled onToggle={toggle} onContinue={jest.fn()} clock={() => now} />,
    );
    expect(screen.getByTestId('rhythm-kept')).toHaveTextContent(
      '0 mudanças · ritmo médio 0 ms · variação 0 ms · colado: não',
    );
    const field = screen.getByLabelText('Digite qualquer coisa');
    for (const [text, at] of [
      ['o', 0],
      ['or', 100],
      ['orl', 300],
      ['orla', 600],
    ] as const) {
      now = at;
      await fireEvent.changeText(field, text);
    }
    expect(screen.getByTestId('rhythm-kept')).toHaveTextContent(
      '3 mudanças · ritmo médio 200 ms · variação 82 ms · colado: não',
    );
    expect(screen.getByTestId('rhythm-echo').props.style).toEqual(
      expect.arrayContaining([expect.objectContaining({ textDecorationLine: 'line-through' })]),
    );
    now = 700;
    await fireEvent.changeText(field, 'orla orla');
    expect(screen.getByTestId('rhythm-kept')).toHaveTextContent(/colado: sim/);
    expect(screen.getByText('O texto não é guardado nem enviado.')).toBeTruthy();
    await fireEvent(
      screen.getByRole('switch', { name: 'Usar meu ritmo para me proteger' }),
      'valueChange',
      false,
    );
    expect(toggle).toHaveBeenCalledWith(false);
  });
});

describe('SEC-40 what we read from your phone', () => {
  const props = {
    prefs: { geo: true, wifi: true, rhythm: true },
    location: { status: 'granted' as const, canAskAgain: true },
    platform: 'android',
    lastSent: FULL,
    onToggle: jest.fn(),
    onAskLocation: jest.fn(),
    onOpenSettings: jest.fn(),
    onClose: jest.fn(),
  };

  it('one card per signal, the switches, and the exact last payload', async () => {
    const onToggle = jest.fn();
    await renderScreen(<SignalsScreen {...props} onToggle={onToggle} />);
    for (const title of [
      'O aparelho',
      'Área aproximada',
      'Rede Wi-Fi',
      'Ritmo de digitação e toque',
      'Troca de chip',
    ]) {
      expect(screen.getByRole('header', { name: title })).toBeTruthy();
    }
    expect(
      screen.getByText('No Android, isso também precisa da localização ativada.'),
    ).toBeTruthy();
    await fireEvent(screen.getByTestId('switch-geo'), 'valueChange', false);
    await fireEvent(screen.getByTestId('switch-wifi'), 'valueChange', false);
    await fireEvent(screen.getByTestId('switch-rhythm'), 'valueChange', false);
    expect(onToggle.mock.calls).toEqual([
      ['geo', false],
      ['wifi', false],
      ['rhythm', false],
    ]);

    expect(screen.queryByTestId('last-sent')).toBeNull();
    await fireEvent.press(
      screen.getByRole('button', { name: 'Ver o que foi enviado no último acesso' }),
    );
    for (const line of [
      'Área: 7nqhr (cerca de 5 km)',
      'Rede: Wi-Fi, código a3f90000000e21ff',
      'Senha: 3 mudanças, ritmo médio 182 ms',
      'Toques: 14',
      'Aparelho: Android 15, físico, sem root',
      'Origem: celular',
    ]) {
      expect(screen.getByText(line)).toBeTruthy();
    }
    expect(
      screen.getByText('Esta cópia fica só no seu celular. A Orla não guarda esses dados.'),
    ).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: 'Fechar' }));
    expect(props.onClose).toHaveBeenCalled();
  });

  it('a scenario payload and missing sections read honestly', async () => {
    await renderScreen(
      <SignalsScreen
        {...props}
        platform="ios"
        lastSent={{
          schema_version: 'app-signals-v1',
          source: 'scenario',
          scenario: 'new_wifi',
          collected_at: FULL.collected_at,
          typing: { ...FULL.typing!, field: 'pix_amount' },
          touch: null,
          geo: { geohash: null, permission: 'denied' },
          network: { kind: 'cellular', wifi_hash: null },
          device: {
            platform: 'ios',
            os_major: 18,
            physical: null,
            rooted: null,
            app_version: '0.1.0',
          },
        }}
      />,
    );
    expect(
      screen.queryByText('No Android, isso também precisa da localização ativada.'),
    ).toBeNull();
    await fireEvent.press(
      screen.getByRole('button', { name: 'Ver o que foi enviado no último acesso' }),
    );
    expect(
      screen.getByText('Área aproximada: A localização está desligada nos ajustes do celular.'),
    ).toBeTruthy();
    expect(screen.getByText('Rede: dados móveis')).toBeTruthy();
    expect(screen.getByText('Valor do Pix: 3 mudanças, ritmo médio 182 ms')).toBeTruthy();
    expect(screen.getByText('Aparelho: iOS 18, —, root não verificado')).toBeTruthy();
    expect(screen.getByText('Origem: cenário de demonstração (new_wifi)')).toBeTruthy();
  });

  it('nothing sent yet, and everything off', async () => {
    await renderScreen(
      <SignalsScreen
        {...props}
        lastSent={{
          schema_version: 'app-signals-v1',
          source: 'device',
          collected_at: FULL.collected_at,
          network: { kind: 'wifi', wifi_hash: null },
          device: { ...FULL.device!, physical: false, rooted: true },
        }}
      />,
    );
    await fireEvent.press(
      screen.getByRole('button', { name: 'Ver o que foi enviado no último acesso' }),
    );
    expect(screen.getByText('Área aproximada: Não enviado: desligado por você')).toBeTruthy();
    expect(
      screen.getByText('Ritmo de digitação e toque: Não enviado: desligado por você'),
    ).toBeTruthy();
    expect(screen.getByText('Rede: Wi-Fi, código —')).toBeTruthy();
    expect(screen.getByText('Aparelho: Android 15, emulador, com root')).toBeTruthy();
  });

  it('an empty last payload and an unknown network', async () => {
    await renderScreen(<SignalsScreen {...props} lastSent={null} />);
    await fireEvent.press(
      screen.getByRole('button', { name: 'Ver o que foi enviado no último acesso' }),
    );
    expect(screen.getByText('Nada foi enviado deste celular ainda.')).toBeTruthy();
  });

  it('location denied in the OS: ask again, or open the settings', async () => {
    const ask = jest.fn();
    const settings = jest.fn();
    const view = await renderScreen(
      <SignalsScreen
        {...props}
        location={{ status: 'denied', canAskAgain: true }}
        onAskLocation={ask}
        onOpenSettings={settings}
      />,
    );
    expect(screen.getByText('A localização está desligada nos ajustes do celular.')).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: 'Permitir localização' }));
    expect(ask).toHaveBeenCalled();
    await view.rerender(
      <SignalsScreen
        {...props}
        location={{ status: 'denied', canAskAgain: false }}
        onAskLocation={ask}
        onOpenSettings={settings}
      />,
    );
    await fireEvent.press(screen.getByRole('button', { name: 'Abrir ajustes' }));
    expect(settings).toHaveBeenCalled();
  });

  it('location never asked: offers it', async () => {
    const ask = jest.fn();
    await renderScreen(
      <SignalsScreen
        {...props}
        lastSent={{ ...FULL, network: { kind: 'unknown', wifi_hash: null }, device: null }}
        location={{ status: 'undetermined', canAskAgain: true }}
        onAskLocation={ask}
      />,
    );
    await fireEvent.press(screen.getByRole('button', { name: 'Permitir localização' }));
    expect(ask).toHaveBeenCalled();
    await fireEvent.press(
      screen.getByRole('button', { name: 'Ver o que foi enviado no último acesso' }),
    );
    expect(screen.getByText('Rede: não identificada')).toBeTruthy();
    expect(screen.getByText('O aparelho: Não enviado: desligado por você')).toBeTruthy();
  });
});
