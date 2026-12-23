/** QA 5.7b (ADR-0052 Q11): one key per draft, also around the "replace" dialog. */
import { BankClient } from '../api/client';
import { SessionManager } from '../api/session';
import type { Operation, Recipient } from '../api/types';
import { scriptedFetch, uuidSequence } from '../test/fakes';
import { PixFlow } from './pixFlow';

const RECIPIENT: Recipient = {
  key_type: 'phone',
  masked_key: '+5511•••••4321',
  name: 'João S.',
  masked_document: '***.123.456-**',
  bank: 'Banco Exemplo 001',
};

const OP: Operation = {
  operation_id: 'op-1',
  kind: 'pix',
  status: 'completed',
  amount_brl: '150.00',
  created_at: '2026-12-23T12:00:00Z',
  review_deadline: null,
  result: null,
  details: { recipient_name: 'João S.', recipient_key_type: 'phone' },
};

const PHONE = '+5511987654321';

function setup(replies: ({ status: number; body?: unknown } | Error)[]) {
  const { impl, calls } = scriptedFetch(replies);
  const session = new SessionManager();
  session.start({
    token: 'tok',
    idle_timeout_seconds: 600,
    handle: 'marina',
    first_name: 'Marina',
    password_set: true,
  });
  const client = new BankClient({
    baseUrl: 'http://bank.test',
    session,
    fetchImpl: impl,
    maxAttempts: 1,
    sleep: async () => undefined,
  });
  const flow = new PixFlow({
    client,
    uuid: uuidSequence(),
    signals: { build: jest.fn(async () => null) },
  });
  const keys = () =>
    calls.filter((c) => c.url.endsWith('/v1/pix')).map((c) => c.headers['Idempotency-Key']);
  return { flow, keys };
}

const sent = { status: 200, body: { status: 'completed', operation: OP } };

describe('QA 5.7b Q11: the replace dialog and the key of a draft', () => {
  it('cancel ("Conferir o Pix anterior") keeps the pending key for the original draft', async () => {
    const { flow, keys } = setup([new Error('offline'), sent]);
    flow.choose(PHONE, RECIPIENT);
    flow.setAmount('150.00');
    expect(await flow.confirm()).toEqual({ kind: 'unconfirmed' });
    flow.start();
    flow.choose(PHONE, RECIPIENT);
    flow.setAmount('200.00');
    expect(flow.replacesUnanswered).toBe(true);
    // The dialog's cancel: no review opens. The person comes back to the first Pix.
    flow.start();
    flow.choose(PHONE, RECIPIENT);
    flow.setAmount('150.00');
    expect(flow.replacesUnanswered).toBe(false);
    expect(flow.awaitingAnswer).toBe(true);
    await flow.confirm();
    expect(keys()).toHaveLength(2);
    expect(keys()[1]).toBe(keys()[0]);
  });

  it('a second tap and a re-render of the review never draw a second key for the same draft', async () => {
    const { flow, keys } = setup([new Error('offline'), sent]);
    flow.choose(PHONE, RECIPIENT);
    flow.setAmount('150.00');
    flow.openReview();
    flow.openReview();
    await flow.confirm();
    flow.openReview();
    await flow.confirm();
    expect(new Set(keys()).size).toBe(1);
  });

  // BUG (major): "Fazer o novo Pix" replaces the unanswered send as soon as PIX-12 opens,
  // before the new Pix is sent. Closing that review and going back to the first recipient and
  // amount then draws a new key for a Pix that may already have booked, with no dialog.
  test.failing(
    'confirming the dialog but not sending keeps the first draft resumable under its key',
    async () => {
      const { flow, keys } = setup([new Error('offline'), sent]);
      flow.choose(PHONE, RECIPIENT);
      flow.setAmount('150.00');
      expect(await flow.confirm()).toEqual({ kind: 'unconfirmed' });
      // A different amount; the dialog; "Fazer o novo Pix" opens PIX-12.
      flow.start();
      flow.choose(PHONE, RECIPIENT);
      flow.setAmount('200.00');
      expect(flow.replacesUnanswered).toBe(true);
      flow.openReview();
      // The person closes the review without "Enviar Pix" and makes the first Pix again.
      flow.start();
      flow.choose(PHONE, RECIPIENT);
      flow.setAmount('150.00');
      flow.openReview();
      await flow.confirm();
      expect(keys()).toHaveLength(2);
      expect(keys()[1]).toBe(keys()[0]);
    },
  );
});
