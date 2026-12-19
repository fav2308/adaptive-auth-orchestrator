/**
 * What the palette's search answers (ADR-0043, ADR-0051). No ``server-only`` here: the palette,
 * a client component, reads these; the search itself runs on the server (``search.ts``).
 */

/** A decision found by the API: by the customer's CPF, or by its case id. */
export interface DecisionHit {
  kind: "customer" | "decision";
  eventId: string;
  consumerId: string;
  useCase: string;
  outcome: string;
  decidedAt: string;
  /** Waiting for a verdict now: it opens on the case desk, else on its trace. */
  pending: boolean;
}

/** What the palette may show: ids, names, a score and a masked CPF; never the CPF itself. */
export type SearchHit =
  | { kind: "case"; eventId: string; consumerId: string; useCase: string; score: number }
  | DecisionHit
  | { kind: "costCenter"; costCenter: string; businessUnit: string };

/** The hits, and what the palette says about the query (ADR-0051). */
export interface SearchAnswer {
  hits: SearchHit[];
  /** The CPF searched, masked, when the query was a valid CPF. */
  maskedCpf: string | null;
  /** Eleven digits whose check digits are wrong: nothing was searched. */
  invalidCpf: boolean;
}

export const NO_ANSWER: SearchAnswer = { hits: [], maskedCpf: null, invalidCpf: false };
