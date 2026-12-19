"use client";

import { useActionState, useState } from "react";
import { useFormStatus } from "react-dom";

import { recordVerdict } from "@/app/reviews/actions";
import { format, type Messages } from "@/i18n/messages";
import type { Verdict } from "@/lib/types";

const VERDICTS: Verdict[] = ["legitimate", "fraud", "inconclusive"];
const MAX_NOTES = 1000;

function Submit({ t }: { t: Messages }) {
  const { pending } = useFormStatus();
  return (
    <button type="submit" className="button button--block" disabled={pending} aria-busy={pending}>
      {pending ? t.verdict.submitting : t.verdict.submit}
    </button>
  );
}

interface Props {
  eventId: string;
  idempotencyKey: string;
  operatorId: string;
  recommendation: Verdict | null;
  t: Messages;
}

/** The analyst decides: the agent's recommendation is shown, never preselected. */
export function VerdictForm({ eventId, idempotencyKey, operatorId, recommendation, t }: Props) {
  const [state, action] = useActionState(recordVerdict, { error: null });
  const [chosen, setChosen] = useState<Verdict | null>(null);
  return (
    <form action={action} className="verdict-form">
      <input type="hidden" name="eventId" value={eventId} />
      <input type="hidden" name="idempotencyKey" value={idempotencyKey} />
      <fieldset>
        <legend>{t.verdict.legend}</legend>
        {VERDICTS.map((verdict, index) => (
          <label key={verdict} className={`choice choice--${verdict}`}>
            <input
              type="radio"
              name="verdict"
              value={verdict}
              required
              data-hotkey={String(index + 1)}
              aria-keyshortcuts={String(index + 1)}
              onChange={() => setChosen(verdict)}
            />
            <span className="choice__text">
              <strong>{t.verdict.options[verdict]}</strong>
              <span className="muted"> — {t.verdict.hints[verdict]}</span>
            </span>
            {recommendation === verdict && (
              <span className="choice__ai">{t.verdict.suggested}</span>
            )}
            <kbd className="kbd" aria-hidden="true">
              {index + 1}
            </kbd>
          </label>
        ))}
      </fieldset>
      {chosen && recommendation && (
        <p className="muted" role="status">
          {chosen === recommendation ? t.verdict.agrees : t.verdict.disagrees}
        </p>
      )}
      <label className="field">
        <span>{t.verdict.notes}</span>
        <textarea name="notes" rows={3} maxLength={MAX_NOTES} aria-describedby="notes-hint" />
        <span id="notes-hint" className="muted">
          {t.verdict.notesHint}
        </span>
      </label>
      <p className="notice notice--info">{format(t.verdict.final, { operator: operatorId })}</p>
      <Submit t={t} />
      {state.error && (
        <p className="form-error" role="alert">
          {t.verdict.errors[state.error]}
        </p>
      )}
    </form>
  );
}
