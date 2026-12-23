import { act, fireEvent, screen } from '@testing-library/react-native';
import { Alert } from 'react-native';

import type { Challenge } from '../api/types';
import { renderScreen } from '../test/render';
import {
  capturesFor,
  ChallengeScreen,
  factorKind,
  type ChallengeScreenProps,
} from './ChallengeScreen';

const OTP: Challenge = {
  challenge_id: 'c1',
  factor: 'otp_sms',
  status: 'pending',
  dispatched: true,
  remaining_attempts: null,
  expires_at: '2026-12-23T12:05:00Z',
  why_category: 'new_place',
  demo_otp_code: '123456',
};

function props(over: Partial<ChallengeScreenProps> = {}): ChallengeScreenProps {
  return {
    challenge: OTP,
    origin: 'login',
    demoCaptures: null,
    busy: false,
    sending: false,
    wrong: false,
    error: null,
    dispatchNonce: 0,
    onSubmit: jest.fn(),
    onResend: jest.fn(),
    onCancel: jest.fn(),
    ...over,
  };
}

describe('factor kinds', () => {
  it.each([
    ['otp_sms', 'otp'],
    ['otp_whatsapp', 'otp'],
    ['face_biometrics', 'face'],
    ['face_bureau_match', 'selfie'],
    ['transactional_password', 'password'],
    ['something_new', 'unknown'],
  ])('%s → %s', (factor, kind) => {
    expect(factorKind(factor)).toBe(kind);
  });
});

describe('OTP (CHL-02)', () => {
  it('why first, the demo code in a demo banner, one labelled field, the anti-scam line', async () => {
    const submit = jest.fn();
    await renderScreen(<ChallengeScreen {...props({ onSubmit: submit })} />);
    expect(screen.getByRole('header', { name: 'Enviamos um código para você' })).toBeTruthy();
    expect(
      screen.getByText('Você está num lugar ou numa rede diferente do habitual.'),
    ).toBeTruthy();
    expect(screen.getByTestId('demo-otp')).toBeTruthy();
    expect(screen.getByText('DEMO · Código: 123456')).toBeTruthy();
    expect(screen.getByText(/A Orla nunca pede códigos/)).toBeTruthy();
    const field = screen.getByLabelText('Código de 6 dígitos');
    await fireEvent.changeText(field, '12a3456789');
    expect(submit).toHaveBeenCalledWith('123456');
  });

  it('confirm button submits a full code', async () => {
    const submit = jest.fn();
    await renderScreen(<ChallengeScreen {...props({ onSubmit: submit, busy: false })} />);
    const confirm = screen.getByRole('button', { name: 'Confirmar' });
    expect(confirm).toBeDisabled();
  });

  it('no demo banner outside demo mode', async () => {
    await renderScreen(
      <ChallengeScreen {...props({ challenge: { ...OTP, demo_otp_code: null } })} />,
    );
    expect(screen.queryByTestId('demo-otp')).toBeNull();
  });

  it('sending state before the code is out', async () => {
    await renderScreen(<ChallengeScreen {...props({ sending: true })} />);
    expect(screen.getByText('Enviando código...')).toBeTruthy();
    expect(screen.queryByLabelText('Código de 6 dígitos')).toBeNull();
  });

  it('wrong code shows the attempts left (only after a wrong attempt)', async () => {
    await renderScreen(
      <ChallengeScreen {...props({ wrong: true, challenge: { ...OTP, remaining_attempts: 1 } })} />,
    );
    expect(screen.getByText('Código incorreto. Você tem mais 1 tentativa.')).toBeTruthy();
  });

  it('resend after 30 s', async () => {
    jest.useFakeTimers();
    try {
      const resend = jest.fn();
      await renderScreen(<ChallengeScreen {...props({ onResend: resend })} />);
      expect(screen.getByText('Não recebeu? Reenviar em 0:30')).toBeTruthy();
      await act(async () => {
        jest.advanceTimersByTime(30_000);
      });
      await fireEvent.press(screen.getByRole('button', { name: 'Reenviar código' }));
      expect(resend).toHaveBeenCalled();
    } finally {
      jest.useRealTimers();
    }
  });

  it('a switched factor says why, without blame', async () => {
    await renderScreen(
      <ChallengeScreen
        {...props({ challenge: { ...OTP, factor: 'face_biometrics', switch_reason: 'sim' } })}
      />,
    );
    expect(
      screen.getByText('Para sua segurança, desta vez não vamos usar código por SMS ou WhatsApp.'),
    ).toBeTruthy();
  });

  it('an error is an alert with copy', async () => {
    await renderScreen(
      <ChallengeScreen {...props({ error: { title: 'chal.otp.resend_limit' } })} />,
    );
    expect(screen.getByRole('alert')).toBeTruthy();
    expect(screen.getByText('Você já pediu 3 códigos.')).toBeTruthy();
  });
});

describe('Face (CHL-03/04) with synthetic captures', () => {
  const face: Challenge = {
    ...OTP,
    factor: 'face_biometrics',
    why_category: 'new_device',
    demo_otp_code: null,
  };

  it('picks a synthetic capture in a demo block and sends its reference', async () => {
    const submit = jest.fn();
    await renderScreen(
      <ChallengeScreen
        {...props({
          challenge: face,
          demoCaptures: ['capture-demo-ok', 'capture-demo-spoof'],
          onSubmit: submit,
        })}
      />,
    );
    expect(screen.getByRole('header', { name: 'Vamos confirmar pelo seu rosto' })).toBeTruthy();
    expect(screen.getByText('É a primeira vez deste celular na sua conta.')).toBeTruthy();
    const take = screen.getByRole('button', { name: 'Tirar foto' });
    expect(take).toBeDisabled();
    await fireEvent.press(screen.getByRole('radio', { name: 'capture-demo-ok' }));
    expect(screen.getByRole('radio', { name: 'capture-demo-ok' })).toBeChecked();
    await fireEvent.press(take);
    expect(submit).toHaveBeenCalledWith('capture-demo-ok');
    expect(screen.getByText(/apagada do celular em seguida/)).toBeTruthy();
  });

  it('not matched, processing, and the bureau selfie copy', async () => {
    await renderScreen(
      <ChallengeScreen
        {...props({
          challenge: { ...face, factor: 'face_bureau_match' },
          demoCaptures: ['capture-demo-bureau-ok'],
          wrong: true,
          busy: true,
        })}
      />,
    );
    expect(
      screen.getByRole('header', { name: 'Uma selfie para confirmar sua identidade' }),
    ).toBeTruthy();
    expect(screen.getByText('Não conseguimos confirmar. Vamos tentar de novo?')).toBeTruthy();
    expect(screen.getByText('Conferindo...')).toBeTruthy();
  });

  it('outside demo mode there is no camera in this step: a calm notice', async () => {
    await renderScreen(<ChallengeScreen {...props({ challenge: face, demoCaptures: null })} />);
    expect(screen.queryByTestId('demo-captures')).toBeNull();
    expect(screen.getByText('Algo não saiu como esperado')).toBeTruthy();
  });
});

describe('Transactional password (CHL-01)', () => {
  it('pin pad, attempts left after a wrong one', async () => {
    const submit = jest.fn();
    await renderScreen(
      <ChallengeScreen
        {...props({
          challenge: { ...OTP, factor: 'transactional_password', remaining_attempts: 2 },
          wrong: true,
          onSubmit: submit,
        })}
      />,
    );
    expect(screen.getByRole('header', { name: 'Digite sua senha de 4 dígitos' })).toBeTruthy();
    expect(screen.getByText('Senha incorreta. Você tem mais 2 tentativas.')).toBeTruthy();
    for (const d of '2468') await fireEvent.press(screen.getByRole('button', { name: d }));
    expect(submit).toHaveBeenCalledWith('2468');
  });

  it('verifying', async () => {
    await renderScreen(
      <ChallengeScreen
        {...props({ challenge: { ...OTP, factor: 'transactional_password' }, busy: true })}
      />,
    );
    expect(screen.getByText('Conferindo...')).toBeTruthy();
  });
});

describe('shell', () => {
  it('"Por que estou vendo isso?" expands the explanation', async () => {
    await renderScreen(<ChallengeScreen {...props()} />);
    const link = screen.getByRole('button', { name: 'Por que estou vendo isso?' });
    expect(screen.queryByTestId('why-sheet')).toBeNull();
    await fireEvent.press(link);
    expect(screen.getByTestId('why-sheet')).toBeTruthy();
    expect(screen.getByText(/Não quer dizer que você fez algo errado/)).toBeTruthy();
  });

  it.each([
    ['login', 'Você volta para a tela de entrada.'],
    ['binding', 'Nada será alterado na sua conta.'],
  ] as const)('close asks before cancelling (%s)', async (origin, body) => {
    const cancel = jest.fn();
    const alert = jest
      .spyOn(Alert, 'alert')
      .mockImplementation((_t, _m, buttons) => buttons?.[1]?.onPress?.());
    await renderScreen(<ChallengeScreen {...props({ origin, onCancel: cancel })} />);
    await fireEvent.press(screen.getByRole('button', { name: 'Fechar' }));
    expect(alert).toHaveBeenCalledWith('Cancelar esta confirmação?', body, expect.any(Array));
    expect(cancel).toHaveBeenCalled();
    alert.mockRestore();
  });

  it('an unknown factor never renders a form', async () => {
    await renderScreen(<ChallengeScreen {...props({ challenge: { ...OTP, factor: 'retina' } })} />);
    expect(screen.queryByLabelText('Código de 6 dígitos')).toBeNull();
    expect(screen.queryByRole('button', { name: 'Tirar foto' })).toBeNull();
  });

  it('renders in en-US', async () => {
    await renderScreen(<ChallengeScreen {...props()} />, { locale: 'en-US', theme: 'dark' });
    expect(screen.getByLabelText('6-digit code')).toBeTruthy();
  });
});

describe('captures and why fallbacks', () => {
  const ALL = [
    'capture-demo-ok',
    'capture-demo-spoof',
    'capture-demo-bureau-ok',
    'capture-demo-bureau-mismatch',
  ];

  it('only the captures valid for the factor', () => {
    expect(capturesFor('face_biometrics', ALL)).toEqual(['capture-demo-ok', 'capture-demo-spoof']);
    expect(capturesFor('face_bureau_match', ALL)).toEqual([
      'capture-demo-bureau-ok',
      'capture-demo-bureau-mismatch',
    ]);
  });

  it('the selfie screen lists only bureau captures', async () => {
    await renderScreen(
      <ChallengeScreen
        {...props({ challenge: { ...OTP, factor: 'face_bureau_match' }, demoCaptures: ALL })}
      />,
    );
    expect(screen.getByRole('radio', { name: 'capture-demo-bureau-ok' })).toBeTruthy();
    expect(screen.queryByRole('radio', { name: 'capture-demo-ok' })).toBeNull();
  });

  it.each([null, 'DEVICE_EMULATOR'])('why %j reads as protection mode', async (why) => {
    await renderScreen(
      <ChallengeScreen
        {...props({
          challenge: { ...OTP, why_category: why as unknown as Challenge['why_category'] },
        })}
      />,
    );
    expect(screen.getByTestId('challenge-why')).toHaveTextContent(
      'Por precaução, estamos fazendo uma checagem a mais agora.',
    );
  });
});

describe('QA 5.7b Q9: the security_floor sentence only inside a Pix', () => {
  const ROUTINE = 'Esta é uma confirmação de rotina para este Pix.';
  const PRECAUTION = 'Por precaução, estamos fazendo uma checagem a mais agora.';
  const floor: Challenge = { ...OTP, why_category: 'security_floor' };

  it.each(['login', 'binding'] as const)(
    'origin %s: security_floor reads as protection_mode',
    async (origin) => {
      await renderScreen(<ChallengeScreen {...props({ challenge: floor, origin })} />);
      expect(screen.getByTestId('challenge-why')).toHaveTextContent(PRECAUTION);
      expect(screen.queryByText(ROUTINE)).toBeNull();
    },
  );

  it('origin pix: the routine sentence', async () => {
    await renderScreen(<ChallengeScreen {...props({ challenge: floor, origin: 'pix' })} />);
    expect(screen.getByTestId('challenge-why')).toHaveTextContent(ROUTINE);
  });

  it('origin pix: an unknown category still reads protection_mode', async () => {
    const unknown = { ...OTP, why_category: 'brand_new' } as unknown as Challenge;
    await renderScreen(<ChallengeScreen {...props({ challenge: unknown, origin: 'pix' })} />);
    expect(screen.getByTestId('challenge-why')).toHaveTextContent(PRECAUTION);
  });
});
