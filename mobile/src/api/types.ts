/**
 * Types of the bank backend's contract (bank/README "API", bank_sim routes and models).
 * Money is a decimal string in BRL ("150.00"), never a number. The app never receives reason
 * codes or scores: only a `why_category`.
 */
import type { AppSignalsV1 } from '../signals/appSignals';

export type Money = string;

export type WhyCategory =
  | 'new_device'
  | 'new_place'
  | 'high_value'
  | 'recent_change'
  | 'new_account'
  | 'protection_mode'
  /** Only the routine security floor of the event type (ADR-0052 5.7 Q9). */
  | 'security_floor';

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
  /** OTP factors, once read or sent: where the code goes, masked ("(11) •••••-0001"). */
  masked_phone?: string | null;
}

export interface SessionInfo {
  token: string;
  idle_timeout_seconds: number;
  handle: string;
  first_name: string;
  password_set: boolean;
}

export type OperationStatus = 'awaiting_challenge' | 'completed' | 'denied' | 'in_review';

/**
 * Why an operation ended as it did: a review verdict (`released`, `denied`, `expired`), a
 * credit review that never existed (`not_reviewed`), or money that no longer covered it at
 * booking (`insufficient_funds`, `limit_exceeded`).
 */
export type OperationResult =
  | 'released'
  | 'denied'
  | 'expired'
  | 'not_reviewed'
  | 'insufficient_funds'
  | 'limit_exceeded'
  | (string & {});

/** What the bank keeps of a Pix's recipient (SYNTHETIC, masked). */
export interface PixDetails {
  recipient_name?: string;
  recipient_key_type?: PixKeyType;
  recipient_masked_key?: string;
  recipient_bank?: string;
}

export interface Operation {
  operation_id: string;
  kind: 'pix' | 'credit';
  status: OperationStatus;
  amount_brl: Money;
  created_at: string;
  review_deadline?: string | null;
  result?: OperationResult | null;
  /** When a review released it, if the bank says (it does not yet; QA 5.7 m6). */
  released_at?: string | null;
  details: PixDetails & Record<string, unknown>;
}

export type PixKeyType = 'cpf' | 'phone' | 'email' | 'random';

/** `POST /v1/pix/keys/lookup`: the SYNTHETIC recipient, as the DICT would show it. */
export interface Recipient {
  key_type: PixKeyType;
  masked_key: string;
  name: string;
  masked_document: string;
  bank: string;
}

export type LedgerKind =
  | 'opening_credit'
  | 'pix_out'
  | 'pix_hold'
  | 'pix_hold_release'
  | 'credit_disbursement'
  | (string & {});

export interface StatementLine {
  kind: LedgerKind;
  amount_brl: Money;
  created_at: string;
  operation_id: string | null;
}

/** `GET /v1/me/statement`: the balance, ledger lines and the recent operations. */
export interface Statement {
  balance_brl: Money;
  lines: StatementLine[];
  operations: Operation[];
}

export interface DeviceInfo {
  binding_id: string;
  bound_at: string;
  last_seen_at: string;
  this_device: boolean;
  unbound_at?: string | null;
}

/** `GET /v1/security/devices`: trusted installs (at most `max_trusted`) and previous ones. */
export interface Devices {
  max_trusted: number;
  trusted: DeviceInfo[];
  previous: DeviceInfo[];
}

/** `GET /v1/security/logins`: one login of the last 30 days, a state-level region at most. */
export interface LoginLine {
  occurred_at: string;
  result: 'ok' | 'confirmed' | 'blocked' | (string & {});
  factor_family: 'password' | 'code' | 'face' | null;
  region: string | null;
  this_device: boolean;
}

export interface PeriodLimit {
  per_pix_brl: Money;
  per_day_brl: Money;
}

/** `GET /v1/security/pix-limits`: day (6h to 20h) and night, Brasília time. */
export interface PixLimits {
  day: PeriodLimit;
  night: PeriodLimit;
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
   * Whether the orchestrator accepts scenario events and applies their directives (bank
   * `BANK_DEMO_DIRECTIVES`, since 5.7). The panel shows the line only when it is a boolean.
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
