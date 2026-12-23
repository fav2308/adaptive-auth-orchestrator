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
};
