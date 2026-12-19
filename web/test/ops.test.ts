import { createOpsClient, getOperator, opsConfigFrom, OpsError, type OpsConfig } from "@/lib/ops";

const CONFIG: OpsConfig = {
  apiUrl: "http://api:8000",
  operatorKey: "aaop_test0000_synthetic-not-secret-0000000000",
  timeoutMs: 1000,
};

function fakeFetch(status: number, body: unknown) {
  return vi.fn<typeof fetch>(async () =>
    new Response(JSON.stringify(body), {
      status,
      headers: { "Content-Type": "application/json" },
    }),
  );
}

describe("config", () => {
  it("needs an operator key and normalizes the URL", () => {
    expect(opsConfigFrom({})).toBeNull();
    expect(opsConfigFrom({ AAO_OPERATOR_KEY: "  " })).toBeNull();
    expect(opsConfigFrom({ AAO_OPERATOR_KEY: "k", AAO_API_URL: "http://x:1//" })).toEqual({
      apiUrl: "http://x:1",
      operatorKey: "k",
      timeoutMs: 5000,
    });
    expect(opsConfigFrom({ AAO_OPERATOR_KEY: "k", AAO_API_TIMEOUT_MS: "250" })?.timeoutMs).toBe(250);
    expect(opsConfigFrom({ AAO_OPERATOR_KEY: "k" })?.apiUrl).toBe("http://localhost:8000");
  });
});

describe("client", () => {
  it("sends the key as a bearer token, server side", async () => {
    const fetchImpl = fakeFetch(200, { operator_id: "finops-demo", role: "finops" });
    const me = await getOperator(createOpsClient(CONFIG, fetchImpl));
    expect(me).toEqual({ operator_id: "finops-demo", role: "finops" });
    const [url, init] = fetchImpl.mock.calls[0]!;
    expect(url).toBe("http://api:8000/ops/me");
    expect((init?.headers as Record<string, string>).Authorization).toBe(
      `Bearer ${CONFIG.operatorKey}`,
    );
    expect(init?.cache).toBe("no-store");
  });

  it("posts JSON with an idempotency key", async () => {
    const fetchImpl = fakeFetch(201, { ok: true });
    await createOpsClient(CONFIG, fetchImpl).post("/ops/x", { verdict: "fraud" }, "idem-1");
    const init = fetchImpl.mock.calls[0]![1]!;
    expect(init.method).toBe("POST");
    expect(init.body).toBe('{"verdict":"fraud"}');
    expect((init.headers as Record<string, string>)["Idempotency-Key"]).toBe("idem-1");
  });

  it("posts a read in the body without an idempotency key", async () => {
    const fetchImpl = fakeFetch(200, { kind: "unrecognized", hits: [] });
    await createOpsClient(CONFIG, fetchImpl).post("/ops/search", { query: "abc" });
    const headers = fetchImpl.mock.calls[0]![1]!.headers as Record<string, string>;
    expect(headers["Idempotency-Key"]).toBeUndefined();
    expect(headers["Content-Type"]).toBe("application/json");
  });

  it("only calls operator routes", async () => {
    await expect(createOpsClient(CONFIG, fakeFetch(200, {})).get("/v1/showback")).rejects.toThrow(
      "not an operator route",
    );
  });

  it.each([
    [401, "unauthorized"],
    [403, "forbidden"],
    [503, "unavailable"],
    [404, "http"],
  ] as const)("maps HTTP %s to %s with the API's error code", async (status, kind) => {
    const client = createOpsClient(CONFIG, fakeFetch(status, { error: "SOME_CODE" }));
    const error = await client.get("/ops/me").catch((e: unknown) => e);
    expect(error).toBeInstanceOf(OpsError);
    expect(error).toMatchObject({ kind, status, code: "SOME_CODE" });
  });

  it("is unavailable when the API cannot be reached, and unconfigured without a key", async () => {
    const down = vi.fn<typeof fetch>(async () => {
      throw new TypeError("fetch failed");
    });
    await expect(createOpsClient(CONFIG, down).get("/ops/me")).rejects.toMatchObject({
      kind: "unavailable",
    });
    await expect(createOpsClient(null).get("/ops/me")).rejects.toMatchObject({
      kind: "not_configured",
    });
  });

  it("tolerates an error body that is not JSON", async () => {
    const html = vi.fn<typeof fetch>(async () => new Response("<html>", { status: 502 }));
    await expect(createOpsClient(CONFIG, html).get("/ops/me")).rejects.toMatchObject({
      kind: "unavailable",
      code: undefined,
    });
  });
});
