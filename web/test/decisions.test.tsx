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

import {
  appSignalsTrace,
  decisionRow,
  decisionTrace,
  EVENT_ID,
  OTHER_EVENT_ID,
  SCENARIO_EVENT_ID,
  scenarioTrace,
} from "./fixtures";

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

  it("filters by origin: app, demo scenario or other, and drops anything else", () => {
    for (const origin of ["app", "scenario", "other"] as const) {
      expect(filtersFrom({ origin })).toEqual({ origin });
    }
    expect(filtersFrom({ origin: "bank" })).toEqual({});
    expect(apiQuery({ origin: "scenario" }, NOW, 50)).toBe("?origin=scenario&limit=50");
    expect(filtersQuery({ origin: "other" })).toBe("?origin=other");
    expect(hasFilters({ origin: "app" })).toBe(true);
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

  it("badges a demo-scenario decision DEMO and an app one App, in words, and offers the origin filter", () => {
    const page = {
      items: [
        decisionRow({ event_id: SCENARIO_EVENT_ID, app_source: "scenario", app_scenario: "travel" }),
        decisionRow({ event_id: OTHER_EVENT_ID, app_source: "device", app_scenario: null }),
        decisionRow(),
      ],
      limit: 50,
      next_before: null,
    };
    render(<DecisionList page={page} filters={{ origin: "scenario" }} now={NOW} t={ptBR} locale="pt-BR" />);
    const [, demo, app, plain] = within(screen.getByRole("table")).getAllByRole("row");
    expect(within(demo!).getByText("DEMO · travel")).toHaveAttribute(
      "title",
      expect.stringMatching(/painel de demonstração/),
    );
    expect(within(app!).getByText("App")).toBeInTheDocument();
    expect(within(app!).queryByTestId("demo-badge")).not.toBeInTheDocument();
    expect(within(plain!).queryByText("App")).not.toBeInTheDocument();
    expect(within(plain!).queryByTestId("demo-badge")).not.toBeInTheDocument();
    const origin = within(screen.getByRole("search", { name: "Filtros" })).getByRole("combobox", { name: "Origem" });
    expect(origin).toHaveValue("scenario");
    expect(within(origin).getAllByRole("option").map((o) => o.textContent)).toEqual([
      "Todos",
      "App",
      "Cenário (demo)",
      "Outros",
    ]);
  });

  it("shows a bare DEMO when the scenario id is missing, in English too", () => {
    const page = { items: [decisionRow({ app_source: "scenario", app_scenario: null })], limit: 50, next_before: null };
    render(<DecisionList page={page} filters={{}} now={NOW} t={enUS} locale="en-US" />);
    expect(screen.getByTestId("demo-badge")).toHaveTextContent(/^DEMO$/);
    expect(screen.getByRole("combobox", { name: "Origin" })).toHaveValue("");
    expect(screen.getByRole("option", { name: "Scenario (demo)" })).toBeInTheDocument();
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

describe("app signals on the trace", () => {
  it("marks a demo decision and lists only audited facts with the app codes' meaning", () => {
    render(<TraceView trace={scenarioTrace()} t={ptBR} locale="pt-BR" />);
    expect(screen.getByTestId("demo-badge")).toHaveTextContent("DEMO · new_wifi");
    expect(screen.getByRole("note")).toHaveTextContent(/painel de demonstração.*SINTÉTICOS.*fora do aprendizado/);
    const app = screen.getByRole("region", { name: "Sinais do app" });
    const facts = within(app).getByLabelText("Detalhes");
    expect(facts).toHaveTextContent(/Origemcenário de demonstração · new_wifi/);
    expect(facts).toHaveTextContent(/Contratoapp-signals-v1/);
    expect(facts).toHaveTextContent(/Célula de localização \(0,1°\)registrada/);
    expect(facts).toHaveTextContent(/Rede Wi-Firegistrada/);
    expect(facts).toHaveTextContent(/Ritmo de digitaçãomedido \(8 intervalos\)/);
    expect(facts).toHaveTextContent(/Linha de base do cliente6 amostras/);
    expect(facts).not.toHaveTextContent(/Pix do cliente/);
    expect(within(app).getByText("Na decisão").nextElementSibling).toHaveTextContent("Nenhum.");
    expect(within(app).getByText("Na sombra (rules-v4)")).toBeInTheDocument();
    expect(within(app).getByText("WIFI_NEW_NETWORK")).toBeInTheDocument();
    expect(within(app).getByText(/rede Wi-Fi que o cliente não usou/)).toBeInTheDocument();
    expect(within(app).getByText(/Score em sombra: 62 · pesos provisórios/)).toBeInTheDocument();
    const sections = within(app).getByTestId("app-sections");
    expect(sections).toHaveTextContent(/AparelhoenviadaLocalizaçãoenviadaRedeenviadaDigitaçãoenviadaToquenão enviada/);
    expect(sections).toHaveTextContent(/Permissão de localizaçãoconcedida/);
    expect(sections).toHaveTextContent(/Tipo de redeWi-Fi/);
    expect(sections).toHaveTextContent(/nunca um valor/);
  });

  it.each([
    ["denied", "cellular", /Permissão de localizaçãonegada/, /Tipo de redecelular/],
    ["unavailable", "offline", /Permissão de localizaçãoindisponível/, /Tipo de redesem conexão/],
    ["granted", "unknown", /Permissão de localizaçãoconcedida/, /Tipo de rededesconhecido/],
  ] as const)("shows the permission %s and the network %s", (permission, kind, perm, net) => {
    const trace = scenarioTrace({
      app_signals: appSignalsTrace({
        sections: {
          ...appSignalsTrace().sections!,
          location_permission: permission,
          network_kind: kind,
        },
      }),
    });
    render(<TraceView trace={trace} t={ptBR} locale="pt-BR" />);
    const sections = screen.getByTestId("app-sections");
    expect(sections).toHaveTextContent(perm);
    expect(sections).toHaveTextContent(net);
  });

  it("says a section was not sent, in English, when the app left it out", () => {
    const trace = scenarioTrace({
      app_signals: appSignalsTrace({
        sections: {
          device: "absent",
          location: "absent",
          network: "absent",
          typing: "present",
          touch: "present",
          location_permission: null,
          network_kind: null,
        },
      }),
    });
    render(<TraceView trace={trace} t={enUS} locale="en-US" />);
    const sections = screen.getByTestId("app-sections");
    expect(sections).toHaveTextContent(/Devicenot sentLocationnot sentNetworknot sentTypingsentTouchsent/);
    expect(sections).toHaveTextContent(/Location permissionsection not sent/);
    expect(sections).toHaveTextContent(/Network kindsection not sent/);
  });

  it("reads 'not recorded' when a sent section has no state", () => {
    const trace = scenarioTrace({
      app_signals: appSignalsTrace({
        sections: { ...appSignalsTrace().sections!, location_permission: null, network_kind: null },
      }),
    });
    render(<TraceView trace={trace} t={enUS} locale="en-US" />);
    const sections = screen.getByTestId("app-sections");
    expect(sections).toHaveTextContent(/Location permissionnot recorded/);
    expect(sections).toHaveTextContent(/Network kindnot recorded/);
  });

  it.each([
    [ptBR, "pt-BR", /Seções enviadas pelo appnão registrado/, /anterior ao registro das seções/],
    [enUS, "en-US", /Sections sent by the appnot recorded/, /predates the audit of sections/],
  ] as const)("shows an older decision's sections as not recorded (%#)", (t, locale, head, note) => {
    const trace = scenarioTrace({ app_signals: appSignalsTrace({ sections: null }) });
    render(<TraceView trace={trace} t={t} locale={locale} />);
    const sections = screen.getByTestId("app-sections");
    expect(sections).toHaveTextContent(head);
    expect(sections).toHaveTextContent(note);
    expect(within(sections).queryByRole("term")).not.toBeInTheDocument();
  });

  it("reads a device event in English, with the shadow off and the codes translated", () => {
    const trace = scenarioTrace({
      app_scenario: null,
      app_signals: appSignalsTrace({
        source: "device",
        scenario: null,
        location_recorded: false,
        wifi_network_recorded: false,
        reason_codes: ["APP_DEVICE_ROOTED"],
        shadow: null,
        glossary: { APP_DEVICE_ROOTED: "pt-BR text" },
      }),
    });
    render(<TraceView trace={trace} t={enUS} locale="en-US" />);
    expect(screen.queryByTestId("demo-badge")).not.toBeInTheDocument();
    expect(screen.queryByRole("note")).not.toBeInTheDocument();
    const app = screen.getByRole("region", { name: "App signals" });
    expect(app).toHaveTextContent(/Originphone sensors/);
    expect(app).toHaveTextContent(/Wi-Fi networknot recorded/);
    expect(app).toHaveTextContent(/Typing rhythmnot recorded/);
    expect(app).toHaveTextContent(/Customer baselinenot recorded/);
    expect(within(app).getByText(/self-reported/)).toBeInTheDocument();
    expect(within(app).getByText(/did not run in the shadow/)).toBeInTheDocument();
  });

  it("says when typing was not measured, the baseline did not answer, and counts Pix", () => {
    const trace = scenarioTrace({
      app_signals: appSignalsTrace({
        shadow: {
          ...appSignalsTrace().shadow!,
          typing_measured: false,
          sample_size: null,
          baseline_available: false,
          weights: "approved",
          score: null,
          pix_count_1h: 4,
          reason_codes: [],
        },
      }),
    });
    render(<TraceView trace={trace} t={ptBR} locale="pt-BR" />);
    const app = screen.getByRole("region", { name: "Sinais do app" });
    expect(app).toHaveTextContent(/Ritmo de digitaçãonão medido/);
    expect(app).toHaveTextContent(/Linha de base do clientenão respondeu ou não está disponível/);
    expect(app).toHaveTextContent(/Pix do cliente na última hora4/);
    expect(within(app).getByText(/pesos aprovados/)).toBeInTheDocument();
  });

  it("has no app section and no badge for a decision without app signals", () => {
    render(<TraceView trace={decisionTrace()} t={ptBR} locale="pt-BR" />);
    expect(screen.queryByRole("region", { name: "Sinais do app" })).not.toBeInTheDocument();
    expect(screen.queryByTestId("demo-badge")).not.toBeInTheDocument();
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
