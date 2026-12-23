import { fireEvent, screen } from '@testing-library/react-native';
import { Alert } from 'react-native';

import { renderScreen } from '../test/render';
import { BindingScreen } from './BindingScreen';
import { BoundScreen } from './BoundScreen';
import { ComingSoonScreen } from './ComingSoonScreen';
import { CustomerPickerScreen } from './CustomerPickerScreen';
import { DeniedScreen } from './DeniedScreen';
import { HomeScreen } from './HomeScreen';
import { PasswordScreen } from './PasswordScreen';
import { ReplaceDeviceScreen } from './ReplaceDeviceScreen';
import { ReviewScreen } from './ReviewScreen';
import { SplashScreen } from './SplashScreen';
import { UnavailableScreen } from './UnavailableScreen';
import { WelcomeScreen } from './WelcomeScreen';

const tapPin = async (digits: string) => {
  for (const d of digits) await fireEvent.press(screen.getByRole('button', { name: d }));
};

describe('Splash and welcome', () => {
  it('splash shows the logo, the brand line and the SIMULADO marker', async () => {
    await renderScreen(<SplashScreen />);
    expect(screen.getByLabelText('Orla')).toBeTruthy();
    expect(screen.getByText('Protege sem complicar.')).toBeTruthy();
    expect(
      screen.getByLabelText('Ambiente simulado. Nenhum dado ou dinheiro é real.'),
    ).toBeTruthy();
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('splash says when start-up failed', async () => {
    await renderScreen(<SplashScreen failed />);
    expect(screen.getByRole('alert')).toBeTruthy();
  });

  it('welcome offers both paths, in en-US too', async () => {
    const open = jest.fn();
    const have = jest.fn();
    await renderScreen(<WelcomeScreen onOpenAccount={open} onHaveAccount={have} />, {
      locale: 'en-US',
    });
    expect(screen.getByRole('header', { name: 'Welcome to Orla' })).toBeTruthy();
    expect(screen.getByText('Protection without the hassle.')).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: 'I already have an account' }));
    await fireEvent.press(screen.getByRole('button', { name: 'Open my account' }));
    expect(have).toHaveBeenCalled();
    expect(open).toHaveBeenCalled();
  });

  it('coming soon closes', async () => {
    const close = jest.fn();
    await renderScreen(<ComingSoonScreen onClose={close} />);
    await fireEvent.press(screen.getByRole('button', { name: 'Entendi' }));
    expect(close).toHaveBeenCalled();
  });
});

describe('Customer picker (LOG-10)', () => {
  const noop = () => {};
  it('loading is announced', async () => {
    await renderScreen(
      <CustomerPickerScreen
        state={{ kind: 'loading' }}
        onPick={noop}
        onRetry={noop}
        onOpenAccount={noop}
      />,
    );
    expect(screen.getByLabelText('Carregando')).toBeTruthy();
  });

  it('lists synthetic customers with a masked CPF label', async () => {
    const pick = jest.fn();
    await renderScreen(
      <CustomerPickerScreen
        state={{
          kind: 'ready',
          customers: [{ handle: 'marina', first_name: 'Marina', masked_cpf: '•••.456.789-••' }],
        }}
        onPick={pick}
        onRetry={noop}
        onOpenAccount={noop}
      />,
    );
    await fireEvent.press(
      screen.getByRole('button', { name: 'Marina, CPF fictício terminado em 89' }),
    );
    expect(pick).toHaveBeenCalledWith(expect.objectContaining({ handle: 'marina' }));
  });

  it('empty and offline states', async () => {
    const open = jest.fn();
    const retry = jest.fn();
    const { rerender } = await renderScreen(
      <CustomerPickerScreen
        state={{ kind: 'ready', customers: [] }}
        onPick={noop}
        onRetry={retry}
        onOpenAccount={open}
      />,
    );
    await fireEvent.press(screen.getByRole('button', { name: 'Abrir conta' }));
    expect(open).toHaveBeenCalled();
    await rerender(
      <CustomerPickerScreen
        state={{ kind: 'error', error: { title: 'common.offline.banner' }, offline: true }}
        onPick={noop}
        onRetry={retry}
        onOpenAccount={open}
      />,
    );
    expect(screen.getByText('Precisamos de conexão para entrar num celular novo.')).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: 'Tentar de novo' }));
    expect(retry).toHaveBeenCalled();
  });
});

describe('Login with password (LOG-01 / LOG-11)', () => {
  const base = {
    mode: 'unlock' as const,
    firstName: 'Marina',
    busy: false,
    error: null,
    resetKey: 0,
    onSubmit: jest.fn(),
  };

  it('greets, labels the dots and submits the 4 digits', async () => {
    const submit = jest.fn();
    await renderScreen(<PasswordScreen {...base} onSubmit={submit} />);
    expect(screen.getByRole('header', { name: 'Olá, Marina' })).toBeTruthy();
    expect(screen.getByLabelText('0 de 4 dígitos digitados')).toBeTruthy();
    await tapPin('24');
    expect(screen.getByLabelText('2 de 4 dígitos digitados')).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: 'Apagar' }));
    await tapPin('468');
    expect(submit).toHaveBeenCalledWith('2468');
  });

  it('the pad is disabled while deciding, and says so', async () => {
    const submit = jest.fn();
    await renderScreen(<PasswordScreen {...base} busy onSubmit={submit} />);
    await tapPin('2468');
    expect(submit).not.toHaveBeenCalled();
    expect(screen.getByText('Confirmando com segurança...')).toBeTruthy();
  });

  it('wrong password: an alert with the attempts left, never a code', async () => {
    await renderScreen(
      <PasswordScreen {...base} error={{ title: 'chal.password.wrong', params: { n: 2 } }} />,
    );
    expect(screen.getByRole('alert')).toBeTruthy();
    expect(screen.getByText('Senha incorreta. Você tem mais 2 tentativas.')).toBeTruthy();
    expect(screen.queryByText(/INVALID_CREDENTIALS/)).toBeNull();
  });

  it('offline: a retry that resends the same action', async () => {
    const retry = jest.fn();
    await renderScreen(
      <PasswordScreen {...base} error={{ title: 'login.unlock.offline' }} onRetry={retry} />,
    );
    await fireEvent.press(screen.getByRole('button', { name: 'Tentar de novo' }));
    expect(retry).toHaveBeenCalled();
  });

  it('idle notice and switch account', async () => {
    const switchAccount = jest.fn();
    await renderScreen(<PasswordScreen {...base} notice="idle" onSwitchAccount={switchAccount} />);
    expect(screen.getByText('Por segurança, saímos depois de 10 minutos sem uso.')).toBeTruthy();
    const alert = jest
      .spyOn(Alert, 'alert')
      .mockImplementation((_t, _m, buttons) => buttons?.[1]?.onPress?.());
    await fireEvent.press(screen.getByRole('button', { name: 'Não é você? Trocar de conta' }));
    expect(alert).toHaveBeenCalledWith('Sair desta conta?', expect.any(String), expect.any(Array));
    expect(switchAccount).toHaveBeenCalled();
    alert.mockRestore();
  });

  it('new install: asks for the account password, no switch link', async () => {
    await renderScreen(<PasswordScreen {...base} mode="new" onSwitchAccount={jest.fn()} />);
    expect(screen.getByText('Digite a senha da sua conta')).toBeTruthy();
    expect(screen.queryByRole('button', { name: /Trocar de conta/ })).toBeNull();
  });
});

describe('Binding (LOG-12, LOG-13, LOG-15)', () => {
  it('explains the binding and continues', async () => {
    const go = jest.fn();
    await renderScreen(<BindingScreen busy={false} error={null} onContinue={go} />);
    expect(
      screen.getByRole('header', { name: 'Vamos vincular este celular à sua conta' }),
    ).toBeTruthy();
    expect(screen.getByText(/Você pode ter até 2 celulares de confiança/)).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: 'Continuar' }));
    expect(go).toHaveBeenCalled();
  });

  it('busy and error states', async () => {
    await renderScreen(
      <BindingScreen busy error={{ title: 'common.error.generic.title' }} onContinue={jest.fn()} />,
    );
    expect(screen.getByRole('button', { name: 'Continuar. Confirmando, aguarde' })).toBeDisabled();
    expect(screen.getByRole('alert')).toBeTruthy();
  });

  it('replace which phone: radio choice, then replace', async () => {
    const replace = jest.fn();
    await renderScreen(
      <ReplaceDeviceScreen
        devices={[
          {
            binding_id: 'b1',
            bound_at: '2026-11-02T10:00:00Z',
            last_seen_at: '2026-12-20T10:00:00Z',
          },
          {
            binding_id: 'b2',
            bound_at: '2026-12-01T10:00:00Z',
            last_seen_at: '2026-12-22T10:00:00Z',
          },
        ]}
        busy={false}
        error={null}
        onReplace={replace}
      />,
    );
    expect(
      screen.getByRole('header', { name: 'Você já tem 2 celulares de confiança' }),
    ).toBeTruthy();
    const cta = screen.getByRole('button', { name: 'Substituir este' });
    expect(cta).toBeDisabled();
    const second = screen.getByRole('radio', {
      name: 'Vinculado em 01/12/2026. Último acesso 22/12/2026',
    });
    await fireEvent.press(second);
    expect(screen.getByRole('radio', { name: /01\/12\/2026/ })).toBeChecked();
    await fireEvent.press(cta);
    expect(replace).toHaveBeenCalledWith('b2');
  });

  it('replace screen shows an error', async () => {
    await renderScreen(
      <ReplaceDeviceScreen
        devices={[]}
        busy={false}
        error={{ title: 'common.error.generic.title' }}
        onReplace={jest.fn()}
      />,
    );
    expect(screen.getByRole('alert')).toBeTruthy();
  });

  it('bound', async () => {
    const go = jest.fn();
    await renderScreen(<BoundScreen onContinue={go} />);
    expect(screen.getByText('Pronto. Este celular agora é de confiança.')).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: 'Ir para o início' }));
    expect(go).toHaveBeenCalled();
  });
});

describe('503 calm screen (LOG-05)', () => {
  it('neutral title and body, a retry and the status link', async () => {
    const retry = jest.fn();
    const status = jest.fn();
    await renderScreen(<UnavailableScreen busy={false} onRetry={retry} onStatus={status} />);
    expect(
      screen.getByRole('header', { name: 'Não conseguimos confirmar seu acesso agora' }),
    ).toBeTruthy();
    expect(screen.getByText(/Sua conta e seu dinheiro estão seguros/)).toBeTruthy();
    expect(screen.queryByRole('alert')).toBeNull();
    await fireEvent.press(screen.getByRole('button', { name: 'Tentar de novo' }));
    await fireEvent.press(screen.getByRole('button', { name: 'Ver status do app' }));
    expect(retry).toHaveBeenCalled();
    expect(status).toHaveBeenCalled();
  });

  it('busy while retrying', async () => {
    await renderScreen(<UnavailableScreen busy onRetry={jest.fn()} onStatus={jest.fn()} />, {
      locale: 'en-US',
      theme: 'dark',
    });
    expect(screen.getByRole('button', { name: /Try again\. / })).toBeDisabled();
  });
});

describe('Denied and review', () => {
  it.each([
    [
      'login',
      'Não conseguimos confirmar seu acesso',
      'Por segurança, não entramos na conta agora.',
    ],
    [
      'challenge_failed',
      'Não foi possível confirmar que é você',
      'Por segurança, esta operação não foi feita.',
    ],
  ] as const)('%s: calm stop with next steps', async (variant, title, body) => {
    const back = jest.fn();
    const notMe = jest.fn();
    await renderScreen(
      <DeniedScreen variant={variant} onBack={back} onRestart={jest.fn()} onNotMe={notMe} />,
    );
    expect(screen.getByRole('header', { name: title })).toBeTruthy();
    expect(screen.getByText(body)).toBeTruthy();
    expect(screen.getByText('O que você pode fazer')).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: 'Voltar' }));
    await fireEvent.press(screen.getByRole('button', { name: 'Não fui eu: proteger minha conta' }));
    expect(back).toHaveBeenCalled();
    expect(notMe).toHaveBeenCalled();
  });

  it('expired: start again', async () => {
    const restart = jest.fn();
    await renderScreen(
      <DeniedScreen
        variant="challenge_expired"
        onBack={jest.fn()}
        onRestart={restart}
        onNotMe={jest.fn()}
      />,
    );
    expect(screen.getByText('O tempo para confirmar acabou')).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: 'Começar de novo' }));
    expect(restart).toHaveBeenCalled();
  });

  it('review', async () => {
    const back = jest.fn();
    await renderScreen(<ReviewScreen onBack={back} />);
    expect(screen.getByText('Vamos analisar seu pedido')).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: 'Voltar' }));
    expect(back).toHaveBeenCalled();
  });
});

describe('Home (minimal)', () => {
  const base = {
    firstName: 'Marina',
    hidden: false,
    onToggleHidden: jest.fn(),
    onRetry: jest.fn(),
    onSignOut: jest.fn(),
  };

  it('balance with SIMULADO and an accessible amount', async () => {
    await renderScreen(<HomeScreen {...base} balance={{ kind: 'ready', balance: '12500.00' }} />);
    expect(screen.getByRole('header', { name: 'Olá, Marina' })).toBeTruthy();
    expect(screen.getByTestId('synthetic-badge')).toBeTruthy();
    expect(screen.getByText('R$\u00A012.500,00')).toBeTruthy();
    expect(screen.getByLabelText('Saldo: R$\u00A012.500,00')).toBeTruthy();
  });

  it('hide toggle is a switch; hidden balance is read as hidden', async () => {
    const toggle = jest.fn();
    await renderScreen(
      <HomeScreen
        {...base}
        hidden
        onToggleHidden={toggle}
        balance={{ kind: 'ready', balance: '1.00' }}
      />,
    );
    const sw = screen.getByRole('switch', { name: 'Ocultar saldo' });
    expect(sw).toBeChecked();
    expect(screen.getByLabelText('Saldo oculto')).toBeTruthy();
    expect(screen.queryByText('R$\u00A01,00')).toBeNull();
    await fireEvent.press(sw);
    expect(toggle).toHaveBeenCalled();
  });

  it('loading and error states', async () => {
    const retry = jest.fn();
    const { rerender } = await renderScreen(<HomeScreen {...base} balance={{ kind: 'loading' }} />);
    expect(screen.getByLabelText('Carregando')).toBeTruthy();
    await rerender(<HomeScreen {...base} onRetry={retry} balance={{ kind: 'error' }} />);
    expect(screen.getByText('Não conseguimos mostrar seu saldo agora.')).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: 'Tentar de novo' }));
    expect(retry).toHaveBeenCalled();
  });

  it('sign out asks first', async () => {
    const signOut = jest.fn();
    const alert = jest
      .spyOn(Alert, 'alert')
      .mockImplementation((_t, _m, buttons) => buttons?.[1]?.onPress?.());
    await renderScreen(<HomeScreen {...base} onSignOut={signOut} balance={{ kind: 'loading' }} />);
    await fireEvent.press(screen.getByRole('button', { name: 'Sair' }));
    expect(alert).toHaveBeenCalledWith('Sair desta conta?', expect.any(String), expect.any(Array));
    expect(signOut).toHaveBeenCalled();
    alert.mockRestore();
  });
});
