/**
 * Types of the bank backend's contract (bank/README "API", bank_sim routes and models).
 * Money is a decimal string in BRL ("150.00"), never a number. The app never receives reason
 * codes or scores: only a `why_category`.
 */
import type { AppSignalsV1 } from '../signals/appSignals';

export type Money = string;

export type WhyCategory =
  'new_device' | 'new_place' | 'high_value' | 'recent_change' | 'new_account' | 'protection_mode';

export type ActionStatus = 'completed' | 'challenge_required' | 'denied' | 'in_review';

export type Factor =
  | 'transactional_password'
  | 'otp_sms'
  | 'otp_whatsapp'
  | 'face_biometrics'
  | 'face_bureau_match'
  | (string & {});

export type ChallengeStatus = 'pending' | 'passed' | 'failed' | 'expired';

export type SwitchReason = 'send_failed' | 'sim' | 'otp_suspended';

export interface Challenge {
  challenge_id: string;
  factor: Factor;
  status: ChallengeStatus;
  dispatched: boolean;
  remaining_attempts: number | null;
  expires_at: string;
  why_category: WhyCategory;
  switch_reason?: SwitchReason | null;
  /** Demo mode only: the code the OTP simulator accepts. */
  demo_otp_code?: string | null;
}

export interface SessionInfo {
  token: string;
  idle_timeout_seconds: number;
  handle: string;
  first_name: string;
  password_set: boolean;
}

export interface Operation {
  operation_id: string;
  kind: 'pix' | 'credit';
  status: 'awaiting_challenge' | 'completed' | 'denied' | 'in_review';
  amount_brl: Money;
  created_at: string;
  review_deadline?: string | null;
  result?: string | null;
  details: Record<string, unknown>;
}

export interface ActionResult {
  status: ActionStatus;
  why_category?: WhyCategory | null;
  challenge?: Challenge | null;
  /** Only before a session exists (onboarding, binding, login): the bearer for the challenge. */
  flow_token?: string | null;
  session?: SessionInfo | null;
  operation?: Operation | null;
}

export interface CustomerCard {
  handle: string;
  first_name: string;
  masked_cpf: string;
}

export interface BoundDevice {
  binding_id: string;
  bound_at: string;
  last_seen_at: string;
}

export interface Me {
  handle: string;
  name: string;
  first_name: string;
  masked_cpf: string;
  account_number: string;
  balance_brl: Money;
  password_set: boolean;
}

export interface DemoStatus {
  demo: boolean;
  scenarios: string[];
  /**
   * Whether the orchestrator applies scenario directives. Not sent by the bank yet (only the
   * English `directives_note`); the panel shows the line only when it is a boolean.
   */
  directives?: boolean | null;
  directives_note: string;
  otp_code: string;
  customers: { handle: string; name: string; password: string }[];
  /** Synthetic capture reference -> what the face simulator does with it. */
  face_captures: Record<string, string>;
}

export interface LoginBody {
  handle: string;
  password: string;
  install_id: string;
  device_secret_sha256: string;
  app_signals?: AppSignalsV1;
}

export interface BindBody {
  handle: string;
  password: string;
  install_id: string;
  device_secret: string;
  replace_binding_id?: string;
  app_signals?: AppSignalsV1;
}

export interface AttemptBody {
  factor: Factor;
  answer: string;
}

/** The bank's error body: `{"error": CODE, "message": ...}` plus code-specific extras. */
export interface BankErrorBody {
  error: string;
  message?: string;
  fields?: string[];
  remaining_attempts?: number;
  bound_devices?: BoundDevice[];
}

export interface OpenAccountBody {
  identity_id: string;
  install_id: string;
  device_secret: string;
  app_signals?: AppSignalsV1;
}

export interface PixBody {
  key: string;
  amount_brl: Money;
  app_signals?: AppSignalsV1;
}

/** Demo mode only (`GET /v1/demo/events`): a decision of this customer, never a reason code. */
export interface DemoEvent {
  event_id: string;
  occurred_at: string;
  use_case: string;
  outcome: string;
  amount_brl: Money | null;
  why_category: WhyCategory | null;
  review_deadline: string | null;
  scenario: string | null;
}
