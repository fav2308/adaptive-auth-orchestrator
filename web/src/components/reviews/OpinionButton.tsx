"use client";

import { useActionState } from "react";
import { useFormStatus } from "react-dom";

import { requestOpinion } from "@/app/reviews/actions";
import type { Messages } from "@/i18n/messages";

function Submit({ t }: { t: Messages }) {
  const { pending } = useFormStatus();
  return (
    <button type="submit" className="button" disabled={pending} aria-busy={pending}>
      {pending ? t.opinion.requesting : t.opinion.request}
    </button>
  );
}

/** Ask the case-review agent for a suggestion; reading a case never calls the LLM. */
export function OpinionButton({
  eventId,
  idempotencyKey,
  t,
}: {
  eventId: string;
  idempotencyKey: string;
  t: Messages;
}) {
  const [state, action] = useActionState(requestOpinion, { error: null });
  return (
    <form action={action}>
      <input type="hidden" name="eventId" value={eventId} />
      <input type="hidden" name="idempotencyKey" value={idempotencyKey} />
      <Submit t={t} />
      {state.error && (
        <p className="form-error" role="alert">
          {state.error === "gone" ? t.verdict.errors.gone : t.opinion.errors[state.error]}
        </p>
      )}
    </form>
  );
}
