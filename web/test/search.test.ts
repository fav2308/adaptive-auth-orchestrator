import { OpsError, type OpsClient } from "@/lib/ops";
import { matchCases, matchCostCenters, MAX_HITS, search } from "@/lib/search";

import { caseSummary, EVENT_ID, OTHER_EVENT_ID, SHOWBACK } from "./fixtures";

function client(answers: Record<string, unknown | Error>) {
  const get = vi.fn(async (path: string) => {
    const key = Object.keys(answers).find((prefix) => path.startsWith(prefix));
    const answer = key === undefined ? undefined : answers[key];
    if (answer instanceof Error) throw answer;
    return answer;
  });
  return { get, getText: vi.fn(), post: vi.fn() } as unknown as OpsClient & { get: typeof get };
}

const CASES = [
  caseSummary(),
  caseSummary({ event_id: OTHER_EVENT_ID, consumer_id: "credit-web", use_case: "credit_request", reason_codes: ["GEO_IMPOSSIBLE"] }),
];

describe("matching", () => {
  it("finds cases by event id prefix, consumer, use case or reason code", () => {
    expect(matchCases(CASES, EVENT_ID.slice(0, 6).toUpperCase())).toEqual([
      { kind: "case", eventId: EVENT_ID, consumerId: "pix-app", useCase: "pix", score: 72 },
    ]);
    expect(matchCases(CASES, "credit").map((hit) => hit.kind === "case" && hit.eventId)).toEqual([OTHER_EVENT_ID]);
    expect(matchCases(CASES, "geo_imp")).toHaveLength(1);
    expect(matchCases(CASES, EVENT_ID.slice(4, 10))).toEqual([]);
  });

  it("finds cost centers by code or business unit, and caps the hits", () => {
    expect(matchCostCenters(SHOWBACK.cost_centers, "cc-41")).toEqual([
      expect.objectContaining({ kind: "costCenter", costCenter: "CC-4120" }),
    ]);
    const many = Array.from({ length: 20 }, () => caseSummary());
    expect(matchCases(many, "pix")).toHaveLength(MAX_HITS);
  });
});

describe("search", () => {
  it("searches the analyst's queue and FinOps' cost centers", async () => {
    const analyst = client({ "/ops/me": { operator_id: "ana", role: "analyst" }, "/ops/reviews": CASES });
    expect(await search(" credit ", analyst)).toHaveLength(1);
    const finops = client({ "/ops/me": { operator_id: "bia", role: "finops" }, "/ops/showback": SHOWBACK });
    expect(await search("CC-4120", finops)).toEqual([expect.objectContaining({ costCenter: "CC-4120" })]);
    expect(finops.get).not.toHaveBeenCalledWith(expect.stringMatching(/reviews/));
  });

  it("asks nothing for a too short or too long query", async () => {
    const api = client({});
    expect(await search("a", api)).toEqual([]);
    expect(await search("x".repeat(65), api)).toEqual([]);
    expect(api.get).not.toHaveBeenCalled();
  });

  it("gives no hits when the API fails, and does not hide other errors", async () => {
    expect(await search("pix", client({ "/ops/me": new OpsError("unavailable", 503) }))).toEqual([]);
    await expect(search("pix", client({ "/ops/me": new TypeError("bug") }))).rejects.toThrow("bug");
  });
});
