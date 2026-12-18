import { OpsError, type OpsClient } from "@/lib/ops";
import { askOpinion, decide } from "@/lib/review-actions";

import { EVENT_ID, OTHER_EVENT_ID } from "./fixtures";

/** A client whose `post` answers with `reply` (or throws from it). */
function client(reply: () => Promise<unknown>) {
  const post = vi.fn<(path: string, body: unknown, key: string) => Promise<unknown>>(reply);
  return { get: vi.fn(), getText: vi.fn(), post } as unknown as OpsClient & { post: typeof post };
}

function form(fields: Record<string, string>): FormData {
  const data = new FormData();
  for (const [name, value] of Object.entries(fields)) data.set(name, value);
  return data;
}

const ATTEMPT = "0b1c2d3e-4f50-4a6b-8c7d-9e0f1a2b3c4d";
const VERDICT = {
  verdict_id: "v-1",
  event_id: EVENT_ID,
  verdict: "fraud",
  reviewer: "ana",
  decided_at: "2026-12-17T13:10:00Z",
  agent_recommendation: "fraud",
  agreed_with_agent: true,
  late: false,
};

describe("decide", () => {
  it("opens the next case with the confirmation when the analyst asked for it", async () => {
    const api = client(async () => ({ ...VERDICT, late: true }));
    const fields = { eventId: EVENT_ID, idempotencyKey: ATTEMPT, verdict: "fraud" };
    expect(await decide(form({ ...fields, next: OTHER_EVENT_ID }), api)).toEqual({
      ok: true,
      redirectTo: `/reviews/${OTHER_EVENT_ID}?recorded=${EVENT_ID}&late=1`,
    });
    // Not a case id, or the same case: back to the queue.
    for (const next of ["../../showback", EVENT_ID]) {
      const outcome = await decide(form({ ...fields, next }), api);
      expect(outcome).toEqual({ ok: true, redirectTo: `/reviews?recorded=${EVENT_ID}&late=1` });
    }
  });


  it("posts the verdict with the form's key and goes back to the queue", async () => {
    const api = client(async () => VERDICT);
    const outcome = await decide(
      form({ eventId: EVENT_ID, idempotencyKey: ATTEMPT, verdict: "fraud", notes: "  conferido  " }),
      api,
    );
    expect(api.post).toHaveBeenCalledWith(
      `/ops/reviews/${EVENT_ID}/verdict`,
      { verdict: "fraud", notes: "conferido" },
      ATTEMPT,
    );
    expect(outcome).toEqual({ ok: true, redirectTo: `/reviews?recorded=${EVENT_ID}&late=0` });
  });

  it("sends no reviewer, empty notes as null, and marks a late verdict", async () => {
    const api = client(async () => ({ ...VERDICT, late: true }));
    const outcome = await decide(
      form({ eventId: EVENT_ID, idempotencyKey: ATTEMPT, verdict: "inconclusive", reviewer: "eve" }),
      api,
    );
    expect(api.post).toHaveBeenCalledWith(
      expect.any(String),
      { verdict: "inconclusive", notes: null },
      ATTEMPT,
    );
    expect(outcome).toMatchObject({ ok: true, redirectTo: expect.stringContaining("late=1") });
  });

  it("cuts notes at 1000 characters", async () => {
    const api = client(async () => VERDICT);
    await decide(
      form({ eventId: EVENT_ID, idempotencyKey: ATTEMPT, verdict: "fraud", notes: "x".repeat(1500) }),
      api,
    );
    expect(api.post.mock.calls[0]![1]).toEqual({ verdict: "fraud", notes: "x".repeat(1000) });
  });

  it.each([
    [{ eventId: EVENT_ID, idempotencyKey: ATTEMPT }, "choose"],
    [{ eventId: EVENT_ID, idempotencyKey: ATTEMPT, verdict: "approve" }, "choose"],
    [{ eventId: "../me", idempotencyKey: ATTEMPT, verdict: "fraud" }, "failed"],
    [{ eventId: EVENT_ID, idempotencyKey: "a b", verdict: "fraud" }, "failed"],
  ])("rejects %j without calling the API", async (fields, error) => {
    const api = client(async () => VERDICT);
    expect(await decide(form(fields), api)).toEqual({ ok: false, error });
    expect(api.post).not.toHaveBeenCalled();
  });

  it.each([
    [new OpsError("http", 404, "CASE_NOT_FOUND"), "gone"],
    [new OpsError("http", 422, "IDEMPOTENCY_CONFLICT"), "conflict"],
    [new OpsError("unavailable", 503), "failed"],
  ])("maps %s", async (error, expected) => {
    const api = client(async () => {
      throw error;
    });
    const fields = { eventId: EVENT_ID, idempotencyKey: ATTEMPT, verdict: "legitimate" };
    expect(await decide(form(fields), api)).toEqual({ ok: false, error: expected });
  });

  it("lets programming errors through", async () => {
    const api = client(async () => {
      throw new TypeError("boom");
    });
    const fields = { eventId: EVENT_ID, idempotencyKey: ATTEMPT, verdict: "legitimate" };
    await expect(decide(form(fields), api)).rejects.toThrow("boom");
  });
});

describe("askOpinion", () => {
  it("asks without refresh and shows the case again", async () => {
    const api = client(async () => ({}));
    const outcome = await askOpinion(form({ eventId: EVENT_ID, idempotencyKey: ATTEMPT }), api);
    expect(api.post).toHaveBeenCalledWith(`/ops/reviews/${EVENT_ID}/opinion`, { refresh: false }, ATTEMPT);
    expect(outcome).toEqual({ ok: true, redirectTo: `/reviews/${EVENT_ID}` });
  });

  it.each([
    [new OpsError("unavailable", 503, "OPINION_DISABLED"), "disabled"],
    [new OpsError("unavailable", 503, "OPINION_UNAVAILABLE"), "unavailable"],
    [new OpsError("http", 404, "CASE_NOT_FOUND"), "gone"],
    [new OpsError("unauthorized", 401), "failed"],
  ])("maps %s", async (error, expected) => {
    const api = client(async () => {
      throw error;
    });
    const outcome = await askOpinion(form({ eventId: EVENT_ID, idempotencyKey: ATTEMPT }), api);
    expect(outcome).toEqual({ ok: false, error: expected });
  });

  it("rejects a malformed form and lets programming errors through", async () => {
    const api = client(async () => {
      throw new TypeError("boom");
    });
    expect(await askOpinion(form({ eventId: "x", idempotencyKey: ATTEMPT }), api)).toEqual({
      ok: false,
      error: "failed",
    });
    await expect(
      askOpinion(form({ eventId: EVENT_ID, idempotencyKey: ATTEMPT }), api),
    ).rejects.toThrow("boom");
  });
});
