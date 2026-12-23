import type { BoundDevice, Challenge, WhyCategory } from '../api/types';
import type { DeniedVariant, Origin } from '../flow/authFlow';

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
  Home: undefined;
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
