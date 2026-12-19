import { OpsError, type OpsClient } from "@/lib/ops";
import { matchCases, matchCostCenters, MAX_HITS, NO_ANSWER, search } from "@/lib/search";

import type { CustomerSearchResult } from "@/lib/types";

import {
  caseSummary,
  decisionRow,
  EVENT_ID,
  OTHER_EVENT_ID,
  SHOWBACK,
  SYNTHETIC_CPF,
  SYNTHETIC_CPF_MASKED,
} from "./fixtures";

function client(answers: Record<string, unknown | Error>, searched?: CustomerSearchResult | Error) {
  const get = vi.fn(async (path: string) => {
    const key = Object.keys(answers).find((prefix) => path.startsWith(prefix));
    const answer = key === undefined ? undefined : answers[key];
    if (answer instanceof Error) throw answer;
    return answer;
  });
  const post = vi.fn<(path: string, body: unknown, key?: string) => Promise<unknown>>(async () => {
    if (searched instanceof Error) throw searched;
    return searched;
  });
  return { get, getText: vi.fn(), post } as unknown as OpsClient & {
    get: typeof get;
    post: typeof post;
  };
}

const ANALYST = { "/ops/me": { operator_id: "ana", role: "analyst" } };
const CPF = SYNTHETIC_CPF;
const MASKED = SYNTHETIC_CPF_MASKED;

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
    expect((await search(" credit ", analyst)).hits).toHaveLength(1);
    expect(analyst.post).not.toHaveBeenCalled(); // not a CPF, not a case id
    const finops = client({ "/ops/me": { operator_id: "bia", role: "finops" }, "/ops/showback": SHOWBACK });
    expect((await search("CC-4120", finops)).hits).toEqual([
      expect.objectContaining({ costCenter: "CC-4120" }),
    ]);
    expect(finops.get).not.toHaveBeenCalledWith(expect.stringMatching(/reviews/));
  });

  it("asks nothing for a too short or too long query", async () => {
    const api = client({});
    expect(await search("a", api)).toEqual(NO_ANSWER);
    expect(await search("x".repeat(65), api)).toEqual(NO_ANSWER);
    expect(api.get).not.toHaveBeenCalled();
  });

  it("gives no hits when the API fails, and does not hide other errors", async () => {
    expect(await search("pix", client({ "/ops/me": new OpsError("unavailable", 503) }))).toEqual(NO_ANSWER);
    const failing = client(ANALYST, new OpsError("unavailable", 503));
    expect(await search(CPF, failing)).toEqual(NO_ANSWER);
    await expect(search("pix", client({ "/ops/me": new TypeError("bug") }))).rejects.toThrow("bug");
  });
});

describe("search by CPF or case id (ADR-0051)", () => {
  const pending = { ...decisionRow({ event_id: EVENT_ID, outcome: "manual_review" }), pending_review: true };
  const decided = { ...decisionRow({ event_id: OTHER_EVENT_ID, outcome: "allow" }), pending_review: false };

  it("asks the API for a CPF's decisions, with its digits in the body, and keeps only the mask", async () => {
    const api = client(ANALYST, { kind: "cpf", masked_cpf: MASKED, customers: 1, hits: [pending, decided] });
    const answer = await search("100.055.433-39", api);
    expect(api.post).toHaveBeenCalledWith("/ops/search", { query: CPF, limit: MAX_HITS });
    expect(api.post.mock.calls[0]![2]).toBeUndefined(); // a read: no idempotency key
    expect(api.get).not.toHaveBeenCalledWith(expect.stringMatching(/reviews/));
    expect(answer.maskedCpf).toBe(MASKED);
    expect(answer.invalidCpf).toBe(false);
    expect(answer.hits).toEqual([
      expect.objectContaining({ kind: "customer", eventId: EVENT_ID, pending: true, outcome: "manual_review" }),
      expect.objectContaining({ kind: "customer", eventId: OTHER_EVENT_ID, pending: false }),
    ]);
    expect(JSON.stringify(answer)).not.toContain(CPF);
  });

  it("says when the CPF's check digits are wrong", async () => {
    const api = client(ANALYST, { kind: "invalid_cpf", masked_cpf: null, customers: 0, hits: [] });
    expect(await search("10005543338", api)).toEqual({ ...NO_ANSWER, invalidCpf: true });
  });

  it("finds a case by id in the queue and decided ones through the API, each once", async () => {
    const api = client(
      { ...ANALYST, "/ops/reviews": CASES },
      { kind: "case", masked_cpf: null, customers: 0, hits: [pending, decided] },
    );
    const answer = await search(EVENT_ID.slice(0, 6), api);
    expect(api.post).toHaveBeenCalledWith("/ops/search", { query: EVENT_ID.slice(0, 6), limit: MAX_HITS });
    expect(answer.hits).toEqual([
      expect.objectContaining({ kind: "case", eventId: EVENT_ID }),
      expect.objectContaining({ kind: "decision", eventId: OTHER_EVENT_ID, pending: false }),
    ]);
  });

  it("still finds the queue's cases when the id search fails", async () => {
    const api = client({ ...ANALYST, "/ops/reviews": CASES }, new OpsError("http", 404));
    expect((await search(EVENT_ID.slice(0, 6), api)).hits).toEqual([
      expect.objectContaining({ kind: "case", eventId: EVENT_ID }),
    ]);
    const broken = client({ ...ANALYST, "/ops/reviews": CASES }, new TypeError("bug"));
    await expect(search(EVENT_ID.slice(0, 6), broken)).rejects.toThrow("bug");
  });

  it("takes digits shown with the CPF mask as the start of an id", async () => {
    const api = client({ ...ANALYST, "/ops/reviews": [] }, { kind: "case", masked_cpf: null, customers: 0, hits: [] });
    await search("123.4", api);
    expect(api.post).toHaveBeenCalledWith("/ops/search", { query: "1234", limit: MAX_HITS });
  });
});
