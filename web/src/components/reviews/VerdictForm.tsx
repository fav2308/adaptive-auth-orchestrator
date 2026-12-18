"use client";

import { useActionState, useEffect, useRef, useState } from "react";
import { useFormStatus } from "react-dom";

import { recordVerdict } from "@/app/reviews/actions";
import { format, type Messages } from "@/i18n/messages";
import type { Verdict } from "@/lib/types";

import { shortId } from "./ReviewQueue";

const VERDICTS: Verdict[] = ["legitimate", "fraud", "inconclusive"];
const MAX_NOTES = 1000;

function Confirm({ t }: { t: Messages }) {
  const { pending } = useFormStatus();
  return (
    <button type="submit" className="button" disabled={pending} aria-busy={pending}>
      {pending ? t.verdict.submitting : t.verdict.confirm.submit}
    </button>
  );
}

interface Props {
  eventId: string;
  idempotencyKey: string;
  operatorId: string;
  recommendation: Verdict | null;
  /** The case to open after recording, when the queue has another one. */
  nextEventId: string | null;
  t: Messages;
}

/**
 * The analyst decides: the agent's recommendation is shown, never preselected, and nothing is
 * recorded before the analyst confirms in a dialog (a key press only opens it).
 */
export function VerdictForm({
  eventId,
  idempotencyKey,
  operatorId,
  recommendation,
  nextEventId,
  t,
}: Props) {
  const [state, action] = useActionState(recordVerdict, { error: null });
  const [chosen, setChosen] = useState<Verdict | null>(null);
  const [notes, setNotes] = useState("");
  const [confirming, setConfirming] = useState(false);
  const [missing, setMissing] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const element = dialog.current;
    if (!element) return;
    if (confirming && !element.hasAttribute("open")) {
      if (typeof element.showModal === "function") element.showModal();
      else element.setAttribute("open", "");
    } else if (!confirming && element.hasAttribute("open")) {
      if (typeof element.close === "function") element.close();
      else element.removeAttribute("open");
    }
  }, [confirming]);

  function review() {
    if (chosen === null) {
      setMissing(true);
      return;
    }
    setMissing(false);
    setConfirming(true);
  }

  const v = t.verdict;
  const error = missing ? "choose" : state.error;
  return (
    <form action={action} className="verdict-form">
      <input type="hidden" name="eventId" value={eventId} />
      <input type="hidden" name="idempotencyKey" value={idempotencyKey} />
      <fieldset>
        <legend>{v.legend}</legend>
        {VERDICTS.map((verdict, index) => (
          <label key={verdict} className={`choice choice--${verdict}`}>
            <input
              type="radio"
              name="verdict"
              value={verdict}
              required
              data-hotkey={String(index + 1)}
              aria-keyshortcuts={String(index + 1)}
              onChange={() => {
                setChosen(verdict);
                setMissing(false);
              }}
            />
            <span className="choice__text">
              <strong>{v.options[verdict]}</strong>
              <span className="muted"> — {v.hints[verdict]}</span>
            </span>
            {recommendation === verdict && <span className="choice__ai">{v.suggested}</span>}
            <kbd className="kbd" aria-hidden="true">
              {index + 1}
            </kbd>
          </label>
        ))}
      </fieldset>
      {chosen && recommendation && (
        <p className="muted" role="status">
          {chosen === recommendation ? v.agrees : v.disagrees}
        </p>
      )}
      <label className="field">
        <span>{v.notes}</span>
        <textarea
          name="notes"
          rows={3}
          maxLength={MAX_NOTES}
          aria-describedby="notes-hint"
          value={notes}
          onChange={(event) => setNotes(event.target.value)}
        />
        <span id="notes-hint" className="muted">
          {v.notesHint}
        </span>
      </label>
      {nextEventId && (
        <label className="check">
          <input type="checkbox" name="next" value={nextEventId} defaultChecked />
          <span>{v.goNext}</span>
        </label>
      )}
      <p className="notice notice--info">{format(v.final, { operator: operatorId })}</p>
      <div className="verdict-bar">
        <button
          type="button"
          className="button button--block"
          onClick={review}
          data-hotkey="mod+Enter"
          aria-keyshortcuts="Control+Enter Meta+Enter"
          aria-haspopup="dialog"
        >
          {v.review}
          <kbd className="kbd kbd--on-accent" aria-hidden="true">
            ⌘/Ctrl ↵
          </kbd>
        </button>
      </div>
      {error && (
        <p className="form-error" role="alert">
          {v.errors[error]}
        </p>
      )}
      <dialog
        ref={dialog}
        className="confirm"
        aria-labelledby="confirm-title"
        onClose={() => setConfirming(false)}
        onCancel={() => setConfirming(false)}
      >
        <h2 id="confirm-title">{v.confirm.title}</h2>
        {chosen && (
          <>
            <p>
              {format(v.confirm.body, {
                verdict: v.options[chosen],
                event: shortId(eventId),
              })}
            </p>
            <p className="muted">
              {notes.trim()
                ? format(v.confirm.notes, { count: notes.trim().length })
                : v.confirm.noNotes}
            </p>
            {recommendation && recommendation !== chosen && (
              <p className="notice notice--warning">
                {format(v.confirm.differs, { recommendation: v.options[recommendation] })}
              </p>
            )}
          </>
        )}
        <div className="confirm__actions">
          <button type="button" className="button button--ghost" onClick={() => setConfirming(false)}>
            {v.confirm.cancel}
          </button>
          <Confirm t={t} />
        </div>
      </dialog>
    </form>
  );
}
