import { OpsError, type OpsClient } from "@/lib/ops";
import { exportShowback } from "@/lib/showback-export";

function client(getText: OpsClient["getText"]): OpsClient {
  return { get: vi.fn(), post: vi.fn(), getText: vi.fn(getText) };
}

const request = (query: string) => new Request(`http://web/showback/export${query}`);

describe("CSV export", () => {
  it("streams the API's CSV as a download, server side", async () => {
    const api = client(async () => ({ body: "period,cost_center\n", contentType: "text/csv" }));
    const response = await exportShowback(request("?period=2026-12"), api);
    expect(response.status).toBe(200);
    expect(await response.text()).toBe("period,cost_center\n");
    expect(response.headers.get("content-disposition")).toBe(
      'attachment; filename="showback-2026-12.csv"',
    );
    expect(response.headers.get("cache-control")).toBe("no-store");
    expect(api.getText).toHaveBeenCalledWith("/ops/showback?period=2026-12&format=csv");
  });

  it("refuses a malformed month without calling the API", async () => {
    const api = client(async () => ({ body: "", contentType: "text/csv" }));
    for (const query of ["", "?period=2026-13", "?period=2026-12%26format%3Djson"]) {
      expect((await exportShowback(request(query), api)).status).toBe(400);
    }
    expect(api.getText).not.toHaveBeenCalled();
  });

  it.each([
    ["forbidden", 403],
    ["unauthorized", 403],
    ["unavailable", 503],
    ["not_configured", 500],
    ["http", 502],
  ] as const)("maps %s to %s", async (kind, status) => {
    const api = client(async () => {
      throw new OpsError(kind);
    });
    expect((await exportShowback(request("?period=2026-12"), api)).status).toBe(status);
  });
});
