import "server-only";

import { OpsError, type OpsClient } from "./ops";
import type { OpinionResult, Verdict, VerdictResult } from "./types";

/**
 * The review desk's writes, behind the server actions (ADR-0039): validate the form, call the
 * API with the form's idempotency key, and say where to go next or what went wrong. The
 * reviewer is never sent: the API takes it from the operator key.
 */

export type OpinionError = "disabled" | "unavailable" | "gone" | "failed";
export type VerdictError = "choose" | "gone" | "conflict" | "failed";
export type Outcome<E> = { ok: true; redirectTo: string } | { ok: false; error: E };

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const KEY = /^[A-Za-z0-9-]{8,64}$/;
const VERDICTS: readonly Verdict[] = ["legitimate", "fraud", "inconclusive"];
export const MAX_NOTES = 1000;

function field(form: FormData, name: string): string {
  const value = form.get(name);
  return typeof value === "string" ? value.trim() : "";
}

export async function askOpinion(
  form: FormData,
  client: OpsClient,
): Promise<Outcome<OpinionError>> {
  const eventId = field(form, "eventId");
  const key = field(form, "idempotencyKey");
  if (!UUID.test(eventId) || !KEY.test(key)) return { ok: false, error: "failed" };
  try {
    await client.post<OpinionResult>(`/ops/reviews/${eventId}/opinion`, { refresh: false }, key);
  } catch (error) {
    if (!(error instanceof OpsError)) throw error;
    if (error.status === 404) return { ok: false, error: "gone" };
    if (error.code === "OPINION_DISABLED") return { ok: false, error: "disabled" };
    if (error.code === "OPINION_UNAVAILABLE") return { ok: false, error: "unavailable" };
    return { ok: false, error: "failed" };
  }
  return { ok: true, redirectTo: `/reviews/${eventId}` };
}

export async function decide(form: FormData, client: OpsClient): Promise<Outcome<VerdictError>> {
  const eventId = field(form, "eventId");
  const key = field(form, "idempotencyKey");
  const verdict = field(form, "verdict") as Verdict;
  const notes = field(form, "notes").slice(0, MAX_NOTES);
  if (!UUID.test(eventId) || !KEY.test(key)) return { ok: false, error: "failed" };
  if (!VERDICTS.includes(verdict)) return { ok: false, error: "choose" };
  let result: VerdictResult;
  try {
    result = await client.post<VerdictResult>(
      `/ops/reviews/${eventId}/verdict`,
      { verdict, notes: notes || null },
      key,
    );
  } catch (error) {
    if (!(error instanceof OpsError)) throw error;
    if (error.status === 404) return { ok: false, error: "gone" };
    if (error.status === 422) return { ok: false, error: "conflict" };
    return { ok: false, error: "failed" };
  }
  const query = new URLSearchParams({ recorded: result.event_id, late: result.late ? "1" : "0" });
  // "Next case" is on: open it with the confirmation; otherwise back to the queue.
  const next = field(form, "next");
  if (UUID.test(next) && next.toLowerCase() !== eventId.toLowerCase()) {
    return { ok: true, redirectTo: `/reviews/${next}?${query}` };
  }
  return { ok: true, redirectTo: `/reviews?${query}` };
}
