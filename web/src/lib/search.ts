import "server-only";

import { cpfDigits, isCpfQuery } from "./cpf";
import {
  getOperator,
  getReviewQueue,
  getShowback,
  OpsError,
  searchCustomer,
  type OpsClient,
} from "./ops";
import {
  NO_ANSWER,
  type DecisionHit,
  type SearchAnswer,
  type SearchHit,
} from "./search-types";
import type { CaseSummary, CustomerSearchHit, ShowbackReport } from "./types";

export { NO_ANSWER, type DecisionHit, type SearchAnswer, type SearchHit } from "./search-types";

export const MAX_HITS = 8;
const MIN_QUERY = 2;
const MAX_QUERY = 64;
/** A case id or its start: hex digits and dashes, at least four hex digits (as the API). */
const CASE_ID = /^(?=(?:[^0-9a-f]*[0-9a-f]){4})[0-9a-f-]+$/i;

function ignoreOpsError(error: unknown): null {
  if (error instanceof OpsError) return null;
  throw error;
}

function decisionHit(kind: DecisionHit["kind"], hit: CustomerSearchHit): DecisionHit {
  return {
    kind,
    eventId: hit.event_id,
    consumerId: hit.consumer_id,
    useCase: hit.use_case,
    outcome: hit.outcome,
    decidedAt: hit.decided_at,
    pending: hit.pending_review,
  };
}

/** Cases whose event id starts with the query, or whose consumer, use case or reason matches. */
export function matchCases(cases: CaseSummary[], query: string): SearchHit[] {
  const q = query.trim().toLowerCase();
  return cases
    .filter(
      (item) =>
        item.event_id.toLowerCase().startsWith(q) ||
        item.consumer_id.toLowerCase().includes(q) ||
        item.use_case.toLowerCase().includes(q) ||
        item.reason_codes.some((code) => code.toLowerCase().includes(q)),
    )
    .slice(0, MAX_HITS)
    .map((item) => ({
      kind: "case",
      eventId: item.event_id,
      consumerId: item.consumer_id,
      useCase: item.use_case,
      score: item.score,
    }));
}

/** Cost centers whose code or business unit contains the query. */
export function matchCostCenters(centers: ShowbackReport[], query: string): SearchHit[] {
  const q = query.trim().toLowerCase();
  return centers
    .filter(
      (center) =>
        center.cost_center.toLowerCase().includes(q) ||
        center.business_unit.toLowerCase().includes(q),
    )
    .slice(0, MAX_HITS)
    .map((center) => ({
      kind: "costCenter",
      costCenter: center.cost_center,
      businessUnit: center.business_unit,
    }));
}

/**
 * The analyst's search. A CPF asks the API for the customer's decisions (the API audits it);
 * anything else matches the queue, and a case id also finds decided cases through the API.
 */
async function searchAsAnalyst(query: string, client: OpsClient): Promise<SearchAnswer> {
  if (isCpfQuery(query)) {
    const result = await searchCustomer(cpfDigits(query)!, MAX_HITS, client);
    if (result.kind === "invalid_cpf") return { ...NO_ANSWER, invalidCpf: true };
    return {
      hits: result.hits.map((hit) => decisionHit("customer", hit)),
      maskedCpf: result.masked_cpf,
      invalidCpf: false,
    };
  }
  // Digits typed in the palette are shown as a CPF while typing: an id's start is just digits.
  const id = cpfDigits(query) ?? query;
  const [queue, found] = await Promise.all([
    getReviewQueue(client),
    // Decided cases are a bonus: without them the queue's matches still answer.
    CASE_ID.test(id) ? searchCustomer(id, MAX_HITS, client).catch(ignoreOpsError) : null,
  ]);
  const cases = matchCases(queue, id);
  const seen = new Set(cases.map((hit) => hit.kind === "case" && hit.eventId));
  const decisions =
    found?.kind === "case"
      ? found.hits.filter((hit) => !seen.has(hit.event_id)).map((hit) => decisionHit("decision", hit))
      : [];
  return { ...NO_ANSWER, hits: [...cases, ...decisions].slice(0, MAX_HITS) };
}

/**
 * Search what the operator's role may see, through the API with the operator key: for the
 * analyst a customer by CPF, a case by id or the queue; for FinOps the cost centers of the
 * current month. Nothing is indexed in the browser. An API error gives no hits: the palette
 * still has its commands.
 */
export async function search(query: string, client: OpsClient): Promise<SearchAnswer> {
  const q = query.trim();
  if (q.length < MIN_QUERY || q.length > MAX_QUERY) return NO_ANSWER;
  try {
    const operator = await getOperator(client);
    if (operator.role === "analyst") return await searchAsAnalyst(q, client);
    const centers = (await getShowback(undefined, client)).cost_centers;
    return { ...NO_ANSWER, hits: matchCostCenters(centers, q) };
  } catch (error) {
    if (error instanceof OpsError) return NO_ANSWER;
    throw error;
  }
}
