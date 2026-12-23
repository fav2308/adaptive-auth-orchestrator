import { BankApiError, describeError, isApiError } from './errors';

const http = (status: number, code: string, extra: object = {}) =>
  new BankApiError('http', status, code, { error: code, message: 'raw text', ...extra });

describe('describeError: codes become copy, never shown raw', () => {
  it.each([
    [new BankApiError('network'), 'login', 'login.unlock.offline'],
    [new BankApiError('timeout'), 'read', 'common.offline.banner'],
    [http(401, 'INVALID_CREDENTIALS', { remaining_attempts: 2 }), 'login', 'chal.password.wrong'],
    [http(401, 'INVALID_CREDENTIALS'), 'login', 'common.error.generic.title'],
    [http(423, 'PASSWORD_LOCKED'), 'login', 'login.locked.title'],
    [http(503, 'ORCHESTRATOR_UNAVAILABLE'), 'login', 'login.unavailable.title'],
    [http(401, 'SESSION_EXPIRED'), 'read', 'login.unlock.idle'],
    [http(409, 'CHALLENGE_EXPIRED'), 'challenge', 'chal.failed.expired.title'],
    [http(409, 'CHALLENGE_CLOSED'), 'challenge', 'chal.failed.expired.title'],
    [http(409, 'CHALLENGE_MAX_ATTEMPTS'), 'challenge', 'chal.failed.attempts.title'],
    [http(409, 'CHALLENGE_DISPATCH_LIMIT'), 'challenge', 'chal.otp.resend_limit'],
    [http(409, 'IDEMPOTENCY_REQUEST_IN_PROGRESS'), 'login', 'common.progress.slow'],
    [http(401, 'INVALID_DEVICE_CREDENTIAL'), 'login', 'common.error.generic.title'],
    [http(500, 'SOMETHING_NEW'), 'read', 'common.error.load'],
    [new Error('boom'), 'login', 'common.error.generic.title'],
  ] as const)('%s in %s → %s', (error, context, title) => {
    expect(describeError(error, context).title).toBe(title);
  });

  it('passes the attempts left to the plural', () => {
    expect(
      describeError(http(401, 'INVALID_CREDENTIALS', { remaining_attempts: 1 }), 'login').params,
    ).toEqual({ n: 1 });
  });

  it('isApiError checks the code', () => {
    expect(isApiError(http(409, 'X'), 'X')).toBe(true);
    expect(isApiError(http(409, 'X'), 'Y')).toBe(false);
    expect(isApiError(new Error('x'))).toBe(false);
    expect(new BankApiError('http', 409).boundDevices).toEqual([]);
    expect(new BankApiError('http', 409).remainingAttempts).toBeNull();
  });
});
