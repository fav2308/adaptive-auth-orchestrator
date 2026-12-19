"use server";

import { redirect } from "next/navigation";

import { opsClient } from "@/lib/ops";
import { askOpinion, decide, type OpinionError, type VerdictError } from "@/lib/review-actions";

export type FormState<E> = { error: E | null };

/** Ask the case-review agent; on success, show the case again with the opinion. */
export async function requestOpinion(
  _previous: FormState<OpinionError>,
  form: FormData,
): Promise<FormState<OpinionError>> {
  const outcome = await askOpinion(form, opsClient());
  if (!outcome.ok) return { error: outcome.error };
  redirect(outcome.redirectTo);
}

/** Record the analyst's verdict; on success, back to the queue with a confirmation. */
export async function recordVerdict(
  _previous: FormState<VerdictError>,
  form: FormData,
): Promise<FormState<VerdictError>> {
  const outcome = await decide(form, opsClient());
  if (!outcome.ok) return { error: outcome.error };
  redirect(outcome.redirectTo);
}
