import { render, screen, within } from "@testing-library/react";

import { AnalystDashboard } from "@/components/dashboards/AnalystDashboard";
import {
  barHeights,
  formatDay,
  formatShare,
  OUTCOMES,
  referenceFits,
} from "@/components/dashboards/charts";
import {
  closestToBudget,
  FinopsDashboard,
} from "@/components/dashboards/FinopsDashboard";
import { RoleHome } from "@/components/RoleHome";
import { enUS } from "@/i18n/en-US";
import { ptBR } from "@/i18n/pt-BR";
import {
  createOpsClient,
  getAnalystOverview,
  getFinopsOverview,
} from "@/lib/ops";

import {
  analystOverview,
  caseSummary,
  center,
  EVENT_ID,
  finopsOverview,
  SHOWBACK,
} from "./fixtures";

const NOW = new Date("2026-12-17T13:05:00Z");

function kpi(name: string): HTMLElement {
  return screen.getByText(name, { selector: "dt" }).parentElement!;
}

describe("chart helpers", () => {
  it("scales bars to the tallest value or the reference line", () => {
    expect(barHeights([1, 4, 2])).toEqual([25, 100, 50]);
    expect(barHeights([1, 2], 4)).toEqual([25, 50]);
    expect(barHeights([0, 0])).toEqual([0, 0]);
  });

  it("drops a reference line that would flatten the bars", () => {
    expect(referenceFits([4, 20], 10)).toBe(true);
    expect(referenceFits([4, 20], 40)).toBe(true);
    expect(referenceFits([0.15, 0.2], 5000)).toBe(false);
    expect(referenceFits([0, 0], 1)).toBe(false);
  });

  it("formats days and shares in the reader's language", () => {
    expect(formatDay("2026-12-07", "pt-BR")).toBe("07/12");
    expect(formatDay("2026-12-07", "en-US")).toBe("12/07");
    expect(formatShare("0.7500", "pt-BR")).toBe("75");
    expect(formatShare(0.1234, "en-US")).toBe("12.3");
  });

  it("keeps outcomes in the palette's fixed order", () => {
    expect(OUTCOMES).toEqual(["allow", "deny", "step_up", "manual_review"]);
  });
});

describe("AnalystDashboard", () => {
  it("shows the queue, agreement with the agent and the next cases", () => {
    const late = caseSummary({
      deadline_passed: true,
      review_deadline: "2026-12-17T13:00:00Z",
    });
    render(
      <AnalystDashboard
        overview={analystOverview()}
        queue={[late]}
        now={NOW}
        t={ptBR}
        locale="pt-BR"
      />,
    );
    expect(within(kpi("Casos na fila")).getByText("4")).toBeInTheDocument();
    expect(kpi("Prazo em até 5 min")).toHaveClass("kpi--warning");
    expect(kpi("Prazo estourado")).toHaveClass("kpi--danger");
    expect(
      within(kpi("Caso mais antigo")).getByText("há 2 horas"),
    ).toBeInTheDocument();
    const agreement = kpi("Concordância com o agente");
    expect(within(agreement).getByText("75%")).toBeInTheDocument();
    expect(
      within(agreement).getByText("3 de 4 vereditos com parecer do agente"),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Vereditos nos últimos 3 dias" }),
    ).toBeInTheDocument();

    const next = screen.getByRole("link", { name: EVENT_ID.slice(0, 8) });
    expect(next).toHaveAttribute("href", `/reviews/${EVENT_ID}`);
    expect(next.closest("li")).toHaveClass("next-cases--late");
    // The chart's numbers are also in a table.
    expect(
      screen.getByRole("cell", { name: "3 vereditos" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("img", { name: "Distribuição dos resultados" }),
    ).toBeInTheDocument();
    const legend = screen.getByText("Revisão manual").closest("li")!;
    expect(within(legend).getByText("2 (20%)")).toBeInTheDocument();
  });

  it("says when nothing is known instead of inventing numbers", () => {
    const overview = analystOverview({
      queue: {
        ...analystOverview().queue,
        pending: 1000,
        truncated: true,
        oldest_decided_at: null,
      },
      verdicts: {
        ...analystOverview().verdicts,
        agreement_rate: null,
        with_opinion: 0,
      },
      decisions: {
        total: 0,
        by_outcome: { allow: 0, step_up: 0, deny: 0, manual_review: 0 },
      },
    });
    const { rerender } = render(
      <AnalystDashboard
        overview={overview}
        queue={null}
        now={NOW}
        t={enUS}
        locale="en-US"
      />,
    );
    expect(
      within(kpi("Cases in the queue")).getByText(/1,000\+/),
    ).toBeInTheDocument();
    expect(
      screen.getByText("More than 1,000 cases: the numbers are a floor."),
    ).toBeInTheDocument();
    expect(
      screen.getByText("No verdict had an agent opinion in the period."),
    ).toBeInTheDocument();
    expect(screen.getByText("No decisions in the period.")).toBeInTheDocument();
    expect(screen.queryByText("The queue is empty.")).not.toBeInTheDocument();
    rerender(
      <AnalystDashboard
        overview={overview}
        queue={[]}
        now={NOW}
        t={enUS}
        locale="en-US"
      />,
    );
    expect(screen.getByText("The queue is empty.")).toBeInTheDocument();
  });
});

describe("FinopsDashboard", () => {
  it("shows the North Star, the month against the budget and the closest cost centers", () => {
    render(
      <FinopsDashboard
        overview={finopsOverview()}
        showback={SHOWBACK}
        t={ptBR}
        locale="pt-BR"
      />,
    );
    const star = kpi("Autenticações seguras por real");
    expect(within(star).getByText("0,04")).toBeInTheDocument();
    expect(
      within(star).getByText(/7 autenticações seguras · R\$\s24,2857/),
    ).toBeInTheDocument();
    expect(
      within(kpi("Gasto no mês")).getByText(/54,8% de R\$\s310,00/),
    ).toBeInTheDocument();
    expect(
      within(kpi("Ritmo por dia")).getByText("17 de 31 dias do mês"),
    ).toBeInTheDocument();
    expect(kpi("Projeção para o fim do mês (estimativa)")).not.toHaveClass(
      "kpi--danger",
    );
    expect(within(kpi("Sem fricção")).getByText("75%")).toBeInTheDocument();
    expect(
      screen.getByText(/Ritmo do orçamento: R\$\s10,00 por dia/),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: /Abrir o showback/ }),
    ).toHaveAttribute("href", "/showback");
  });

  it("flags a projection over the budget and works without a budget or showback", () => {
    const over = finopsOverview({
      burn: {
        ...finopsOverview().burn,
        projected_over_budget: true,
        projected_pct: "124.00",
      },
    });
    const { rerender } = render(
      <FinopsDashboard
        overview={over}
        showback={null}
        t={enUS}
        locale="en-US"
      />,
    );
    const projection = kpi("Month-end projection (estimate)");
    expect(projection).toHaveClass("kpi--danger");
    expect(
      within(projection).getByText("Over the budget · 124% of the budget"),
    ).toBeInTheDocument();
    expect(
      screen.getByText("No cost center spent anything this month."),
    ).toBeInTheDocument();

    const none = finopsOverview({
      budget_brl: "0.0000",
      consumed_pct: null,
      frictionless_rate: null,
      burn: { ...finopsOverview().burn, projected_pct: null },
      north_star: {
        ...finopsOverview().north_star,
        secured_per_brl: null,
        cost_per_secured_brl: null,
      },
    });
    rerender(
      <FinopsDashboard
        overview={none}
        showback={null}
        t={enUS}
        locale="en-US"
      />,
    );
    expect(
      screen.getByText("No secured authentication this month yet."),
    ).toBeInTheDocument();
    const idle = finopsOverview({
      ...none,
      spent_brl: "0.0000",
      days: [{ day: "2026-12-01", spent_brl: "0.0000" }],
      north_star: { ...none.north_star, spent_brl: "0.0000" },
    });
    rerender(
      <FinopsDashboard
        overview={idle}
        showback={null}
        t={enUS}
        locale="en-US"
      />,
    );
    expect(
      screen.getByText("Nothing spent this month yet."),
    ).toBeInTheDocument();
    expect(screen.getByText("Nothing in the period.")).toBeInTheDocument();
    expect(
      screen.getAllByText("No budget registered").length,
    ).toBeGreaterThanOrEqual(2);
    expect(screen.queryByText(/Budget pace/)).not.toBeInTheDocument();
  });

  it("orders cost centers by budget consumed, then by spend", () => {
    const centers = [
      center({
        cost_center: "CC-A",
        consumed_pct: "40.00",
        spent_brl: "40.0000",
      }),
      center({
        cost_center: "CC-B",
        consumed_pct: null,
        budget_brl: null,
        spent_brl: "90.0000",
      }),
      center({
        cost_center: "CC-C",
        consumed_pct: "95.00",
        spent_brl: "10.0000",
      }),
      center({
        cost_center: "CC-D",
        consumed_pct: "0.00",
        spent_brl: "0.0000",
      }),
    ];
    expect(closestToBudget(centers).map((c) => c.cost_center)).toEqual([
      "CC-C",
      "CC-A",
      "CC-B",
    ]);
    expect(closestToBudget(centers, 1)).toHaveLength(1);
  });
});

describe("home page and API calls", () => {
  it("puts the overview between the heading and the shortcuts", () => {
    render(
      <RoleHome operator={{ operator_id: "ana", role: "analyst" }} t={ptBR}>
        <p>painel</p>
      </RoleHome>,
    );
    expect(
      screen.getByRole("heading", { level: 1, name: "Visão geral" }),
    ).toBeInTheDocument();
    const shortcuts = screen.getByRole("heading", {
      level: 2,
      name: "O que você pode fazer aqui",
    });
    expect(screen.getByText("painel").compareDocumentPosition(shortcuts)).toBe(
      Node.DOCUMENT_POSITION_FOLLOWING,
    );
  });

  it("asks the overview of each role", async () => {
    const fetchImpl = vi.fn(
      async () => new Response(JSON.stringify({}), { status: 200 }),
    );
    const client = createOpsClient(
      { apiUrl: "http://api", operatorKey: "aaop_x_y", timeoutMs: 1000 },
      fetchImpl,
    );
    await getAnalystOverview(14, client);
    await getFinopsOverview("2026-11", client);
    await getFinopsOverview(undefined, client);
    const urls = fetchImpl.mock.calls.map((call) =>
      String((call as unknown[])[0]),
    );
    expect(urls).toEqual([
      "http://api/ops/overview/analyst?days=14",
      "http://api/ops/overview/finops?period=2026-11",
      "http://api/ops/overview/finops",
    ]);
  });
});
