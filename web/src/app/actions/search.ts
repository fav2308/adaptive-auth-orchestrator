"use server";

import { opsClient } from "@/lib/ops";
import { NO_ANSWER, search, type SearchAnswer } from "@/lib/search";

/**
 * The palette's search, run on the server with the operator key. A CPF arrives in the action's
 * body, never in a URL, and only its masked form goes back to the browser (ADR-0051).
 */
export async function searchPalette(query: unknown): Promise<SearchAnswer> {
  if (typeof query !== "string") return NO_ANSWER;
  return search(query, opsClient());
}
