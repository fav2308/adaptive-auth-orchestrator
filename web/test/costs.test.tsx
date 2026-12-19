import { render, screen, within } from "@testing-library/react";

import {
  CATEGORY_SERIES,
  CostExplorer,
  overrunText,
} from "@/components/costs/CostExplorer";
import { ShowbackView } from "@/components/ShowbackView";
import { enUS } from "@/i18n/en-US";
import { ptBR } from "@/i18n/pt-BR";
import { createOpsClient, getCostExplorer } from "@/lib/ops";

import { costExplorer, LLM, SHOWBACK } from "./fixtures";

describe("CostExplorer", () => {
  it("shows the days by category, each cost center's forecast and the cost per item", () => {
    render(<CostExplorer report={costExplorer()} t={ptBR} locale="pt-BR" />);
    expect(
      screen.getByRole("heading", { name: "Explorador de custos" }),
    ).toBeInTheDocument();

    // Day by day, with every category's amount in the table.
    const daily = screen.getByRole("table", {
      name: "Gasto por dia, por categoria",
    });
    const first = within(daily).getAllByRole("row")[1]!;
    expect(within(first).getByText("01/12")).toBeInTheDocument();
    expect(within(first).getByText(/R\$\s40,0000/)).toBeInTheDocument();
    expect(within(first).getByText(/R\$\s61,0000/)).toBeInTheDocument();

    // The forecast says the status in words, riskiest first.
    const forecast = screen
      .getAllByRole("listitem")
      .filter((li) => li.dataset.overrun);
    expect(forecast.map((li) => li.dataset.overrun)).toEqual([
      "reached",
      "within",
    ]);
    expect(
      within(forecast[0]!).getByText("Estourou em 02/12"),
    ).toBeInTheDocument();
    expect(
      within(forecast[0]!).getByText(/1\.860% do orçamento/),
    ).toBeInTheDocument();
    expect(forecast[0]).toHaveClass("forecast__item--danger");
    expect(
      within(forecast[1]!).getByText("Dentro do orçamento"),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("img", { name: "Gasto por dia de CC-3300" }),
    ).toBeInTheDocument();

    const items = screen.getByRole("table", { name: "Custo por item" });
    const face = within(items).getByRole("row", { name: /face_match/ });
    expect(within(face).getByText(/R\$\s7,0000/)).toBeInTheDocument();
    expect(within(face).getByText("57,9%")).toBeInTheDocument();
    expect(within(face).getByText(/Fatores/)).toBeInTheDocument();
  });

  it("names forecasts and the empty month in English", () => {
    const base = costExplorer().cost_centers[1]!;
    expect(
      overrunText(
        { ...base, overrun: "forecast", overrun_on: "2026-12-25" },
        enUS,
        "en-US",
      ),
    ).toBe("Goes over on 12/25");
    expect(overrunText({ ...base, overrun: "no_budget" }, enUS, "en-US")).toBe(
      "No budget",
    );
    render(
      <CostExplorer
        report={costExplorer({
          items: [],
          cost_centers: [],
          days: [
            {
              day: "2026-12-01",
              total_brl: "0.0000",
              by_category: {
                factor: "0.0000",
                enrichment: "0.0000",
                llm: "0.0000",
              },
            },
          ],
        })}
        t={enUS}
        locale="en-US"
      />,
    );
    expect(screen.getByText("No item billed this month.")).toBeInTheDocument();
    expect(screen.getByText("Nothing in the period.")).toBeInTheDocument();
    expect(CATEGORY_SERIES).toEqual(["factor", "enrichment", "llm"]);
  });

  it("sits in the showback page, which still shows when the explorer fails", () => {
    const { rerender } = render(
      <ShowbackView
        data={SHOWBACK}
        llm={LLM}
        costs={costExplorer()}
        currentPeriod="2026-12"
        t={ptBR}
        locale="pt-BR"
      />,
    );
    expect(
      screen.getByRole("heading", { name: "Explorador de custos" }),
    ).toBeInTheDocument();
    rerender(
      <ShowbackView
        data={SHOWBACK}
        llm={LLM}
        costs={null}
        currentPeriod="2026-12"
        t={ptBR}
        locale="pt-BR"
      />,
    );
    expect(
      screen.queryByRole("heading", { name: "Explorador de custos" }),
    ).not.toBeInTheDocument();
    expect(
      screen.getByText(/O explorador de custos não respondeu agora/),
    ).toBeInTheDocument();
  });

  it("asks the API for the month", async () => {
    const fetchImpl = vi.fn(
      async () => new Response(JSON.stringify({}), { status: 200 }),
    );
    const client = createOpsClient(
      { apiUrl: "http://api", operatorKey: "aaop_x_y", timeoutMs: 1000 },
      fetchImpl,
    );
    await getCostExplorer("2026-11", client);
    await getCostExplorer(undefined, client);
    expect(
      fetchImpl.mock.calls.map((call) => String((call as unknown[])[0])),
    ).toEqual(["http://api/ops/costs?period=2026-11", "http://api/ops/costs"]);
  });
});
