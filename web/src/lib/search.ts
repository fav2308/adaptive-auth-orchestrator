import "server-only";

import {
  getOperator,
  getReviewQueue,
  getShowback,
  OpsError,
  type OpsClient,
} from "./ops";
import type { CaseSummary, ShowbackReport } from "./types";

/** What the palette may show: only ids, names and a score; never personal data. */
export type SearchHit =
  | { kind: "case"; eventId: string; consumerId: string; useCase: string; score: number }
  | { kind: "costCenter"; costCenter: string; businessUnit: string };

export const MAX_HITS = 8;
const MIN_QUERY = 2;
const MAX_QUERY = 64;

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
 * Search what the operator's role may see, through the API with the operator key: the
 * analyst's queue, or FinOps' cost centers of the current month. Nothing is indexed in the
 * browser. An API error gives no hits: the palette still has its commands.
 */
export async function search(query: string, client: OpsClient): Promise<SearchHit[]> {
  const q = query.trim();
  if (q.length < MIN_QUERY || q.length > MAX_QUERY) return [];
  try {
    const operator = await getOperator(client);
    if (operator.role === "analyst") return matchCases(await getReviewQueue(client), q);
    return matchCostCenters((await getShowback(undefined, client)).cost_centers, q);
  } catch (error) {
    if (error instanceof OpsError) return [];
    throw error;
  }
}
