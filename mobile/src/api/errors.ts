/**
 * Errors of the bank client, and their mapping to the copywriter's text. A raw error code is
 * never shown to the customer: `describeError` turns every error into copy keys.
 */
import type { CopyKey, Params } from '../i18n';
import type { BankErrorBody, BoundDevice } from './types';

export type ApiErrorKind = 'http' | 'network' | 'timeout' | 'invalid_response';

export class BankApiError extends Error {
  constructor(
    public readonly kind: ApiErrorKind,
    public readonly status: number | null = null,
    public readonly code: string | null = null,
    public readonly body: BankErrorBody | null = null,
  ) {
    super(code ?? kind);
    this.name = 'BankApiError';
  }

  get remainingAttempts(): number | null {
    const n = this.body?.remaining_attempts;
    return typeof n === 'number' ? n : null;
  }

  get boundDevices(): BoundDevice[] {
    return Array.isArray(this.body?.bound_devices) ? this.body.bound_devices : [];
  }

  /** Worth retrying with the same Idempotency-Key: the request may not have run. */
  get retryable(): boolean {
    return (
      this.kind === 'network' ||
      this.kind === 'timeout' ||
      this.code === 'IDEMPOTENCY_REQUEST_IN_PROGRESS'
    );
  }
}

export function isApiError(error: unknown, code?: string): error is BankApiError {
  return error instanceof BankApiError && (code === undefined || error.code === code);
}

/** What the screen says for an error: copy keys only. */
export interface ErrorCopy {
  title: CopyKey;
  body?: CopyKey;
  params?: Params;
}

const GENERIC: ErrorCopy = {
  title: 'common.error.generic.title',
  body: 'common.error.generic.body',
};

export type ErrorContext = 'login' | 'challenge' | 'read';

export function describeError(error: unknown, context: ErrorContext): ErrorCopy {
  if (!(error instanceof BankApiError)) return GENERIC;
  if (error.kind === 'network' || error.kind === 'timeout') {
    if (context === 'login') return { title: 'login.unlock.offline' };
    return { title: 'common.offline.banner' };
  }
  switch (error.code) {
    case 'INVALID_CREDENTIALS': {
      const n = error.remainingAttempts;
      return n === null ? GENERIC : { title: 'chal.password.wrong', params: { n } };
    }
    case 'PASSWORD_LOCKED':
      return { title: 'login.locked.title', body: 'login.locked.body' };
    case 'ORCHESTRATOR_UNAVAILABLE':
      return { title: 'login.unavailable.title', body: 'login.unavailable.body' };
    case 'SESSION_EXPIRED':
      return { title: 'login.unlock.idle' };
    case 'CHALLENGE_EXPIRED':
    case 'CHALLENGE_CLOSED':
    case 'CHALLENGE_NOT_FOUND':
      return { title: 'chal.failed.expired.title', body: 'chal.failed.expired.body' };
    case 'CHALLENGE_MAX_ATTEMPTS':
    case 'CHALLENGE_NO_FACTOR_AVAILABLE':
      return { title: 'chal.failed.attempts.title' };
    case 'CHALLENGE_DISPATCH_LIMIT':
      return { title: 'chal.otp.resend_limit' };
    case 'IDEMPOTENCY_REQUEST_IN_PROGRESS':
      return { title: 'common.progress.slow' };
    default:
      return context === 'read' ? { title: 'common.error.load' } : GENERIC;
  }
}
