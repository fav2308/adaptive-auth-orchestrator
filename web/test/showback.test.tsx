import { render, screen, within } from "@testing-library/react";

import { BudgetBar } from "@/components/BudgetBar";
import { RoleNav } from "@/components/RoleNav";
import { ShowbackView } from "@/components/ShowbackView";
import { enUS } from "@/i18n/en-US";
import { ptBR } from "@/i18n/pt-BR";
import { barWidth, budgetStatus } from "@/lib/budget";
import { absMoney, isNegative, isPositive, sumMoney } from "@/lib/money";
import { currentPeriod, formatPeriod, isPeriod, shiftPeriod } from "@/lib/period";

import { center, LLM, SHOWBACK } from "./fixtures";

const nbsp = (text: string | null) => (text ?? "").replace(/\s/g, " ");

describe("money", () => {
  it("adds decimal strings exactly", () => {
    expect(sumMoney(["0.1000", "0.2000"])).toBe("0.3000");
    expect(sumMoney(["90071992547409.9300", "0.0700"])).toBe("90071992547410.0000");
    expect(sumMoney(["-40.0000", "10.5"])).toBe("-29.5000");
    expect(sumMoney([])).toBe("0.0000");
    expect(absMoney("-40.0000")).toBe("40.0000");
    expect(isNegative("-0.0001")).toBe(true);
    expect(isPositive("0.0000")).toBe(false);
    expect(() => sumMoney(["1e3"])).toThrow("not a money amount");
  });
});

describe("periods", () => {
  it("validates, shifts across years and formats in each language", () => {
    expect(isPeriod("2026-12")).toBe(true);
    expect(isPeriod("2026-13")).toBe(false);
    expect(isPeriod(["2026-12"])).toBe(false);
    expect(shiftPeriod("2026-12", 1)).toBe("2027-01");
    expect(shiftPeriod("2026-01", -1)).toBe("2025-12");
    expect(shiftPeriod("2026-05", -17)).toBe("2024-12");
    expect(() => shiftPeriod("2026", 1)).toThrow();
    expect(formatPeriod("2026-12", "pt-BR")).toBe("Dezembro de 2026");
    expect(formatPeriod("2026-12", "en-US")).toBe("December 2026");
    expect(formatPeriod("nope", "en-US")).toBe("nope");
  });

  it("uses the Brasília month", () => {
    // 01:00 UTC on 1 Jan is still 31 Dec in Brasília (UTC-3).
    expect(currentPeriod(new Date("2027-01-01T01:00:00Z"))).toBe("2026-12");
    expect(currentPeriod(new Date("2027-01-01T04:00:00Z"))).toBe("2027-01");
  });
});

describe("budget status", () => {
  it.each([
    [null, "none", 0],
    ["0", "ok", 0],
    ["79.99", "ok", 79.99],
    ["80.00", "warning", 80],
    ["99.99", "warning", 99.99],
    ["100.00", "over", 100],
    ["250.00", "over", 100],
  ] as const)("%s%% → %s", (pct, status, width) => {
    expect(budgetStatus(pct)).toBe(status);
    expect(barWidth(pct)).toBe(width);
  });

  it("shows the bar, status and what is left", () => {
    render(<BudgetBar report={center()} t={ptBR} locale="pt-BR" />);
    const bar = screen.getByRole("progressbar", { name: "Orçamentos" });
    expect(bar).toHaveAttribute("aria-valuenow", "85.05");
    expect(nbsp(bar.getAttribute("aria-valuetext"))).toBe(
      "85,05% de R$ 1.000,00. Atenção: passou de 80%",
    );
    expect(nbsp(bar.parentElement!.textContent)).toContain("Restam R$ 149,50");
    expect(bar.parentElement).toHaveAttribute("data-status", "warning");
  });

  it("says by how much a budget is exceeded, and when there is none", () => {
    const { rerender } = render(
      <BudgetBar report={SHOWBACK.cost_centers[1]!} t={enUS} locale="en-US" />,
    );
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "100");
    expect(screen.getByText(/Over budget by R\$40\.00/)).toBeInTheDocument();
    rerender(<BudgetBar report={SHOWBACK.cost_centers[2]!} t={enUS} locale="en-US" />);
    expect(screen.queryByRole("progressbar")).not.toBeInTheDocument();
    expect(screen.getByText("No budget set")).toBeInTheDocument();
  });
});

describe("ShowbackView", () => {
  function view(locale: "pt-BR" | "en-US" = "pt-BR", currentPeriod = "2026-12") {
    return render(
      <ShowbackView
        data={SHOWBACK}
        llm={LLM}
        currentPeriod={currentPeriod}
        t={locale === "pt-BR" ? ptBR : enUS}
        locale={locale}
      />,
    );
  }

  it("shows totals and the cost center × category matrix", () => {
    view();
    expect(nbsp(screen.getByText("Gasto no mês").nextSibling!.textContent)).toBe("R$ 1.150,50");
    const matrix = screen.getByRole("table", { name: "Por centro de custo e categoria" });
    const row = within(matrix).getByRole("row", { name: /^CC-4120/ });
    const cells = within(row).getAllByRole("cell").map((cell) => nbsp(cell.textContent));
    expect(cells).toEqual(["R$ 250,40", "R$ 600,00", "R$ 0,10", "R$ 850,50"]);
  });

  it("lists budgets with alerts, unregistered spend and line detail", () => {
    view();
    const cards = screen.getAllByRole("listitem").filter((li) => li.dataset.costCenter);
    expect(cards.map((c) => c.dataset.costCenter)).toEqual(["CC-4120", "CC-3300", "CC-0001"]);
    expect(nbsp(cards[0]!.textContent)).toContain("Alerta de 80% em 10/12/2026, 12:30");
    expect(cards[1]!.textContent).toContain("Orçamento estourado");
    expect(cards[2]!.textContent).toContain("Sem consumidor ativo");
    expect(cards[2]!.textContent).toContain("Nenhum custo registrado neste mês.");
    const detail = within(cards[1]!).getByRole("row", { name: /pix-app/ });
    expect(nbsp(detail.textContent)).toContain("Pix");
    expect(nbsp(detail.textContent)).toContain("R$ 40,0000"); // over-budget share
  });

  it("navigates months and exports the shown month", () => {
    view("en-US", "2026-12");
    expect(screen.getByText("December 2026")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Previous month/ })).toHaveAttribute(
      "href",
      "/showback?period=2026-11",
    );
    expect(screen.queryByRole("link", { name: /Next month/ })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Export CSV" })).toHaveAttribute(
      "href",
      "/showback/export?period=2026-12",
    );
    expect(screen.queryByRole("link", { name: "Current month" })).not.toBeInTheDocument();
  });

  it("offers the next and current month when looking at the past", () => {
    view("en-US", "2027-02");
    expect(screen.getByRole("link", { name: /Next month/ })).toHaveAttribute(
      "href",
      "/showback?period=2027-01",
    );
    expect(screen.getByRole("link", { name: "Current month" })).toHaveAttribute("href", "/showback");
  });

  it("shows LLM cost by agent with the total", () => {
    view("en-US");
    const table = screen.getByRole("table", { name: "LLM cost by agent" });
    const row = within(table).getByRole("row", { name: /case-reviewer/ });
    expect(nbsp(row.textContent)).toContain("4,200");
    expect(nbsp(row.textContent)).toContain("R$0.0800");
    expect(within(table).getByRole("row", { name: /^Total/ })).toHaveTextContent("R$0.1000");
  });

  it("says when there is nothing yet", () => {
    render(
      <ShowbackView
        data={{ ...SHOWBACK, cost_centers: [] }}
        llm={{ runs: 0, by_agent: [], by_cost_center: {}, total_brl: "0.0000" }}
        currentPeriod="2026-12"
        t={ptBR}
        locale="pt-BR"
      />,
    );
    expect(screen.getByText("Nenhum centro de custo neste mês.")).toBeInTheDocument();
    expect(screen.getByText("Nenhuma execução de agente ainda.")).toBeInTheDocument();
  });
});

describe("RoleNav", () => {
  it("marks the current screen and shows only the role's screens", () => {
    const { rerender } = render(<RoleNav role="finops" current="showback" t={ptBR} />);
    expect(screen.getByRole("link", { name: "Showback" })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: "Início" })).not.toHaveAttribute("aria-current");
    rerender(<RoleNav role="analyst" current="home" t={enUS} />);
    expect(screen.queryByRole("link", { name: "Showback" })).not.toBeInTheDocument();
  });
});
