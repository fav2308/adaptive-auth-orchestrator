import { render, screen, within } from "@testing-library/react";

import { DecisionList } from "@/components/decisions/DecisionList";
import { timelineBars, TraceView } from "@/components/decisions/TraceView";
import { navFor } from "@/components/shell/nav";
import { enUS } from "@/i18n/en-US";
import { ptBR } from "@/i18n/pt-BR";
import { apiQuery, filtersFrom, filtersQuery, hasFilters } from "@/lib/decision-filters";
import { formatMs } from "@/lib/format";
import { createOpsClient, getDecisions, getDecisionTrace } from "@/lib/ops";
import { keyAction } from "@/shortcuts/keys";

import { decisionRow, decisionTrace, EVENT_ID, OTHER_EVENT_ID } from "./fixtures";

const NOW = new Date("2026-12-17T13:05:00Z");

describe("explorer filters", () => {
  it("keeps only well-formed values, as the API's patterns", () => {
    expect(
      filtersFrom({
        use_case: "pix",
        outcome: "deny",
        consumer_id: "pix-app",
        cost_center: "CC-3300",
        reason_code: "device_new",
        min_score: "80",
        max_score: "20",
        window: "24h",
        before: "17",
      }),
    ).toEqual({
      use_case: "pix",
      outcome: "deny",
      consumer_id: "pix-app",
      cost_center: "CC-3300",
      reason_code: "DEVICE_NEW",
      min_score: 20,
      max_score: 80,
      window: "24h",
      before: 17,
    });
    expect(
      filtersFrom({
        use_case: "transfer",
        outcome: ["deny"],
        consumer_id: "Pix App",
        reason_code: "DROP TABLE",
        min_score: "101",
        max_score: "-1",
        window: "1y",
        before: "0",
      }),
    ).toEqual({});
  });

  it("turns the window into the API's `since` and keeps the URL readable", () => {
    const filters = { outcome: "deny" as const, window: "1h" as const, before: 9 };
    expect(apiQuery(filters, NOW, 50)).toBe(
      "?outcome=deny&before=9&since=2026-12-17T12%3A05%3A00.000Z&limit=50",
    );
    expect(filtersQuery(filters)).toBe("?outcome=deny&window=1h&before=9");
    expect(filtersQuery({})).toBe("");
    expect(hasFilters({ before: 3 })).toBe(false);
    expect(hasFilters({ outcome: "deny" })).toBe(true);
  });

  it("formats durations by size", () => {
    expect(formatMs(0.04, "pt-BR")).toBe("0,04 ms");
    expect(formatMs(12.34, "en-US")).toBe("12.3 ms");
    expect(formatMs(271.6, "en-US")).toBe("272 ms");
  });
});

describe("DecisionList", () => {
  it("lists decisions with time, cost and flags, and pages back and forth keeping filters", () => {
    const page = { items: [decisionRow()], limit: 50, next_before: 42 };
    render(
      <DecisionList page={page} filters={{ outcome: "manual_review", before: 90 }} now={NOW} t={ptBR} locale="pt-BR" />,
    );
    const row = within(screen.getByRole("table")).getAllByRole("row")[1]!;
    expect(row).toHaveTextContent(/há 5 minutos.*3f1c2a9e.*pix-app.*R\$\s1\.500,00.*Revisão manual.*35.*271 ms.*R\$\s0,1500/);
    expect(within(row).getByText("Degradada")).toBeInTheDocument();
    expect(within(row).getByText("Sombra diverge")).toBeInTheDocument();
    expect(within(row).getByRole("link", { name: "Abrir o trace da decisão 3f1c2a9e" })).toHaveAttribute(
      "href",
      `/decisions/${EVENT_ID}`,
    );
    expect(screen.getByRole("link", { name: "Mais antigas" })).toHaveAttribute(
      "href",
      "/decisions?outcome=manual_review&before=42",
    );
    expect(screen.getByRole("link", { name: "Voltar às mais recentes" })).toHaveAttribute(
      "href",
      "/decisions?outcome=manual_review",
    );
    const filters = screen.getByRole("search", { name: "Filtros" });
    expect(within(filters).getByRole("combobox", { name: "Resultado" })).toHaveValue("manual_review");
    expect(within(filters).getByRole("link", { name: "Limpar" })).toHaveAttribute("href", "/decisions");
  });

  it("says when nothing matches, with no pager links on a single page", () => {
    render(<DecisionList page={{ items: [], limit: 50, next_before: null }} filters={{}} now={NOW} t={enUS} locale="en-US" />);
    expect(screen.getByText("No decision matches these filters.")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Older" })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Clear" })).not.toBeInTheDocument();
  });
});

describe("TraceView", () => {
  it("lays out stages one after another and providers in parallel", () => {
    const bars = timelineBars(decisionTrace(), (s) => s.stage);
    expect(bars.map((b) => [b.id, b.start, b.length, b.nested])).toEqual([
      ["enrichment", 0, 260, false],
      ["provider-device-sim", 0, 12, true],
      ["provider-bureau-sim", 0, 250, true],
      ["scoring", 260, 0.04, false],
      ["rules", 260.04, 5.26, false],
    ]);
    const legacy = decisionTrace({ measured_ms: null });
    legacy.stages = legacy.stages.map((s) => ({ ...s, latency_ms: null }));
    expect(timelineBars(legacy, (s) => s.stage).map((b) => b.id)).toEqual([
      "provider-device-sim",
      "provider-bureau-sim",
    ]);
  });

  it("shows the summary, the timeline, each step with its cost, and unclaimed costs", () => {
    const { container } = render(<TraceView trace={decisionTrace()} t={ptBR} locale="pt-BR" />);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Decisão 3f1c2a9e");
    const kpis = container.querySelector("dl.kpis")!;
    expect(kpis).toHaveTextContent(/Tempo total271 ms/);
    expect(kpis).toHaveTextContent(/Custo cobradoR\$\s0,1500/);
    const timeline = screen.getByRole("list", { name: "Tempo de cada etapa da decisão" });
    expect(within(timeline).getAllByRole("listitem")).toHaveLength(5);
    expect(within(timeline).getByText("tempo esgotado")).toBeInTheDocument();

    const enrichment = screen.getByRole("region", { name: "Enriquecimento" });
    expect(within(enrichment).getByRole("table")).toHaveTextContent(/device_fingerprint.*device-sim.*prices-v1.*R\$\s0,1000/);
    const rules = screen.getByRole("region", { name: "Regras e fator" });
    expect(within(rules).getByText("Limite de Pix de conta nova")).toBeInTheDocument();
    expect(within(rules).getByText("retido")).toBeInTheDocument();
    expect(within(rules).getByText("limit_brl")).toBeInTheDocument();
    expect(within(rules).getByText("Fator escolhido")).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Custos do evento sem etapa" })).toHaveTextContent(
      "carrier-sim",
    );
  });

  it("explains a decision recorded before stage times", () => {
    const legacy = decisionTrace({ measured_ms: null, other_costs: [] });
    legacy.stages = legacy.stages.map((s) => ({ ...s, latency_ms: null }));
    render(<TraceView trace={legacy} t={enUS} locale="en-US" />);
    expect(screen.getByText(/predates per-stage timing/)).toBeInTheDocument();
    expect(screen.getByText("not measured")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Event costs without a step" })).not.toBeInTheDocument();
  });
});

describe("reaching the explorer", () => {
  it("is in both roles' navigation and one `g d` away", () => {
    for (const role of ["analyst", "finops"] as const) {
      const hrefs = navFor(role).flatMap((g) => g.items.map((i) => i.href));
      expect(hrefs).toContain("/decisions");
      const press = { key: "d", metaKey: false, ctrlKey: false, altKey: false };
      expect(keyAction(press, { pendingG: true, typing: false, role })).toEqual({
        type: "go",
        href: "/decisions",
      });
    }
    expect(navFor(null).flatMap((g) => g.items.map((i) => i.href))).not.toContain("/decisions");
  });

  it("asks the API with the operator key, server side", async () => {
    const fetchImpl = vi.fn<typeof fetch>(async () => Response.json({ items: [], limit: 50, next_before: null }));
    const client = createOpsClient(
      { apiUrl: "http://api:8000", operatorKey: "aaop_test0000_synthetic-not-secret-0000000000", timeoutMs: 1000 },
      fetchImpl,
    );
    await getDecisions({ use_case: "pix" }, client, NOW);
    await getDecisionTrace(OTHER_EVENT_ID, client);
    expect(fetchImpl.mock.calls.map((call) => String(call[0]))).toEqual([
      "http://api:8000/ops/decisions?use_case=pix&limit=50",
      `http://api:8000/ops/decisions/${OTHER_EVENT_ID}/trace`,
    ]);
  });
});
