"use server";

import { opsClient } from "@/lib/ops";
import { search, type SearchHit } from "@/lib/search";

/** The palette's search, run on the server with the operator key. */
export async function searchPalette(query: unknown): Promise<SearchHit[]> {
  if (typeof query !== "string") return [];
  return search(query, opsClient());
}
