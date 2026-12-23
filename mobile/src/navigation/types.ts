import type { BoundDevice, Challenge, Money, Operation, WhyCategory } from '../api/types';
import type { DeniedVariant, Origin } from '../flow/authFlow';
import type { PixDeniedVariant } from '../flow/pixFlow';
import type { Period } from '../pix/period';

/** The tab bar (README navigation map): Início, Pix, Segurança, Você. */
export type TabName = 'home' | 'pix' | 'security' | 'you';

/** Route params carry no secret: passwords and flow tokens stay in `PendingLogin`. */
export type RootStackParamList = {
  Welcome: undefined;
  ComingSoon: undefined;
  CustomerPicker: undefined;
  Password: { mode: 'unlock' | 'new'; notice?: 'idle' };
  Binding: undefined;
  ReplaceDevice: { devices: BoundDevice[] };
  Challenge: { challenge: Challenge; origin: Origin };
  Unavailable: undefined;
  Denied: { variant: DeniedVariant; why: WhyCategory | null };
  Review: undefined;
  Bound: undefined;
  /** The tab container; `tab` picks the tab (Início by default). */
  Home: { tab?: TabName } | undefined;
  /** HOME-02. */
  Statement: undefined;
  /** Pix send (pix.md). The draft (key, recipient, amount) lives in `PixFlow`, in memory. */
  PixKey: undefined;
  PixRecipient: { firstTime: boolean };
  PixAmount: undefined;
  PixReview: undefined;
  PixChallenge: { challenge: Challenge; context: { amount: Money; name: string } };
  PixSent: { operation: Operation; released: boolean; releasedAt: number | null };
  PixReceipt: { operation: Operation };
  PixDenied: { variant: PixDeniedVariant; period: Period };
  PixHeld: { operation: Operation; why: WhyCategory | null };
  /** Security center reads (SEC-10, SEC-15, SEC-20). */
  SecDevices: undefined;
  SecLogins: undefined;
  SecLimits: undefined;
  /** ONB-02, once per install, before anything is read. */
  Privacy: undefined;
  /** ONB-11 and ONB-12, after the first login or binding on this install. */
  PermissionLocation: undefined;
  PermissionRhythm: undefined;
  /** SEC-40: what we read, the switches and the last payload. */
  Signals: undefined;
  /** DEMO-01, only when the bank reports demo mode. */
  DemoPanel: undefined;
};

export type StartRoute = 'Welcome' | 'CustomerPicker' | 'Password';
