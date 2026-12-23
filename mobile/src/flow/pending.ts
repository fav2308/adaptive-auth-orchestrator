/**
 * What a login flow carries between screens, in memory only: who is logging in, the password
 * between "install not bound" and the binding call (cleared when the flow ends), and the flow
 * token of a pending challenge. Never in navigation params, never on disk.
 */
export interface PendingLogin {
  handle: string;
  firstName: string;
  password: string | null;
  flowToken: string | null;
}

export class PendingStore {
  private value: PendingLogin | null = null;

  get current(): PendingLogin | null {
    return this.value;
  }

  /** A new login flow for this customer: no password, no flow token yet. */
  start(who: { handle: string; firstName: string }): PendingLogin {
    this.value = { handle: who.handle, firstName: who.firstName, password: null, flowToken: null };
    return this.value;
  }

  setPassword(password: string): void {
    if (this.value) this.value = { ...this.value, password };
  }

  setFlowToken(flowToken: string | null): void {
    if (this.value) this.value = { ...this.value, flowToken };
  }

  /** The flow ended without a session (deny, review): forget the password. */
  forgetPassword(): void {
    if (this.value) this.value = { ...this.value, password: null, flowToken: null };
  }

  clear(): void {
    this.value = null;
  }
}

/**
 * The answer to a retry made from the 503 screen, handed back to the screen that made the
 * original call. That screen applies it as if its own call had answered, so a wrong answer,
 * an error or the next step is shown there, and the 503 screen leaves the stack.
 */
export class RetryMailbox<T> {
  private value: T | null = null;

  put(value: T): void {
    this.value = value;
  }

  take(): T | null {
    const value = this.value;
    this.value = null;
    return value;
  }
}
