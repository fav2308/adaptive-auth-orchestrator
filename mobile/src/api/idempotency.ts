/**
 * One user action = one Idempotency-Key (UUIDv4) and one frozen body (ADR-0052 §5). A retry of
 * the same action (network error, timeout, a 503, "still running") resends the same key and
 * the exact same bytes, so the bank replays the first answer or runs it once; a new tap by the
 * person is a new action with a new key.
 */
export interface UserAction<B> {
  readonly key: string;
  readonly body: B;
  /** The serialized body, fixed at creation so a retry cannot change it. */
  readonly json: string;
}

export function createAction<B>(body: B, uuid: () => string): UserAction<B> {
  return Object.freeze({ key: uuid(), body, json: JSON.stringify(body) });
}
