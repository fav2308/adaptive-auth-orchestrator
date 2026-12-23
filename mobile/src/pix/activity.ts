/**
 * Home's activity and the statement (HOME-01, HOME-02) from `GET /v1/me/statement`: one row
 * per operation (a Pix, a loan), newest first, with its status. Held amounts show as "Em
 * análise"; the balance the bank answers already has them reserved (Q-P2).
 */
import type { Devices, Operation, Statement } from '../api/types';
import { fromCents, toCents } from '../format/money';

export type RowStatus = 'done' | 'review' | 'not_sent' | 'confirming';

export interface ActivityRow {
  id: string;
  kind: 'pix' | 'credit';
  direction: 'out' | 'in';
  /** The recipient's masked name (Pix); null for a loan. */
  name: string | null;
  /** Signed: "-120.00" for money out, "5000.00" for money in. */
  amount: string;
  status: RowStatus;
  at: string;
  operation: Operation;
}

const STATUS: Record<Operation['status'], RowStatus> = {
  completed: 'done',
  in_review: 'review',
  denied: 'not_sent',
  awaiting_challenge: 'confirming',
};

export function activityRows(statement: Statement): ActivityRow[] {
  return [...statement.operations]
    .sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at))
    .map((operation) => {
      const out = operation.kind === 'pix';
      const cents = toCents(operation.amount_brl);
      return {
        id: operation.operation_id,
        kind: operation.kind,
        direction: out ? 'out' : 'in',
        name: out ? (operation.details.recipient_name ?? null) : null,
        amount: fromCents(out ? -cents : cents),
        status: STATUS[operation.status] ?? 'confirming',
        at: operation.created_at,
        operation,
      };
    });
}

export type ActivityFilter = 'all' | 'in' | 'out' | 'review';

export function filterRows(rows: readonly ActivityRow[], filter: ActivityFilter): ActivityRow[] {
  switch (filter) {
    case 'in':
      return rows.filter((r) => r.direction === 'in');
    case 'out':
      return rows.filter((r) => r.direction === 'out');
    case 'review':
      return rows.filter((r) => r.status === 'review');
    default:
      return [...rows];
  }
}

/** The newest Pix still in review (Home's status card), if any. */
export function heldPix(statement: Statement): Operation | null {
  return (
    activityRows(statement).find((r) => r.kind === 'pix' && r.status === 'review')?.operation ??
    null
  );
}

const DAY_MS = 24 * 60 * 60 * 1000;

/**
 * Pix money that left or is reserved in the last 24 h, in cents: sent, held, less holds given
 * back (a released hold that became a Pix counts once). For the new-account notice (PIX-11).
 */
export function pixOutLast24hCents(statement: Statement, now: number): number {
  let total = 0;
  for (const line of statement.lines) {
    if (now - Date.parse(line.created_at) > DAY_MS) continue;
    if (line.kind === 'pix_out' || line.kind === 'pix_hold' || line.kind === 'pix_hold_release') {
      total -= toCents(line.amount_brl);
    }
  }
  return Math.max(total, 0);
}

/** ProtectedCard (home.md): never red; "attention" for another phone trusted in 7 days. */
export type Protection = 'ok' | 'basic' | 'attention';

export function protectionState(input: {
  location: boolean;
  rhythm: boolean;
  devices: Devices | null;
  now: number;
}): Protection {
  const recent = input.devices?.trusted.some(
    (d) => !d.this_device && input.now - Date.parse(d.bound_at) <= 7 * DAY_MS,
  );
  if (recent) return 'attention';
  return input.location && input.rhythm ? 'ok' : 'basic';
}
