import { render, screen, within } from "@testing-library/react";

import { PolicyViewer, settingText } from "@/components/policies/PolicyViewer";
import { navFor } from "@/components/shell/nav";
import { enUS } from "@/i18n/en-US";
import { ptBR } from "@/i18n/pt-BR";
import { createOpsClient, getPolicies } from "@/lib/ops";
import {
  bandRows,
  outcomeText,
  ruleChanges,
  ruleText,
  ruleTitle,
  settingChanges,
} from "@/lib/policies";
import { keyAction } from "@/shortcuts/keys";

import { policyOverview, policyView } from "./fixtures";

describe("bandRows", () => {
  it("puts the policy and the floor on the same breakpoints and marks what the floor raised", () => {
    const pix = policyView().use_cases[1]!;
    const rows = bandRows(pix.bands, pix.effective);
    expect(rows.map((r) => [r.from_score, r.to_score, r.raised])).toEqual([
      [0, 29, true],
      [30, 69, false],
      [70, 89, false],
      [90, 100, true],
    ]);
    expect(rows[0]!.policy.outcome).toBe("allow");
    expect(rows[0]!.effective).toEqual({
      outcome: "step_up",
      assurance: "low",
    });
    expect(rows[3]!.effective.outcome).toBe("deny");
  });
});

describe("what a shadow changes", () => {
  it("lists the settings and the policy-wide rules that differ", () => {
    const { active, shadow } = policyOverview();
    expect(
      settingChanges(active, shadow!).map((c) => [c.use_case, c.setting]),
    ).toEqual([["pix", "high_value_from_brl"]]);
    expect(
      ruleChanges(active.rules, shadow!.rules).map((c) => [c.change, c.name]),
    ).toEqual([
      ["changed", "new_account_pix_limit"],
      ["removed", "sim_check"],
      ["added", "bureau_selfie"],
    ]);
    expect(settingChanges(active, active)).toEqual([]);
    expect(ruleChanges(active.rules, active.rules)).toEqual([]);
  });
});

describe("rules and settings in words", () => {
  it("says each known rule in a sentence, in both languages", () => {
    const rules = [
      {
        name: "new_account_pix_limit",
        settings: {
          max_account_age_days: 30,
          limit_brl: "3000.00",
          window_hours: 24,
        },
      },
      {
        name: "face_enrollment",
        settings: { manual_review_without_face: ["profile_change"] },
      },
      {
        name: "face_instead_of_review",
        settings: { use_cases: ["credit_request"] },
      },
      {
        name: "bureau_selfie",
        settings: { use_cases: ["profile_change", "pix"] },
      },
      { name: "sim_check", settings: { max_days: 7 } },
      {
        name: "otp_suspension",
        settings: { on_face_failure: ["profile_change"] },
      },
    ];
    const pt = rules.map((r) => ruleText(r, ptBR, "pt-BR"));
    expect(pt[0]).toMatch(/menos de 30 dias .* 24 h acima de R\$\s3\.000,00/);
    expect(pt[1]).toBe(
      "Sem face cadastrada, Alteração de cadastro vai para revisão manual.",
    );
    expect(pt[2]).toContain("Em Pedido de crédito,");
    expect(pt[3]).toContain("Em Alteração de cadastro e Pix,");
    expect(pt[4]).toContain("últimos 7 dias");
    expect(pt[5]).toContain("Alteração de cadastro suspende o OTP");
    expect(rules.map((r) => ruleTitle(r, enUS))).toContain("SIM check");
    expect(ruleText(rules[3]!, enUS, "en-US")).toContain(
      "On Profile change and Pix,",
    );
    for (const text of [
      ...pt,
      ...rules.map((r) => ruleText(r, enUS, "en-US")),
    ]) {
      expect(text).not.toMatch(/[{}]/);
    }
  });

  it("shows an unknown rule as recorded", () => {
    const rule = { name: "future_rule", settings: { x: 1 } };
    expect(ruleTitle(rule, ptBR)).toBe("future_rule");
    expect(ruleText(rule, ptBR, "pt-BR")).toBe('{"x":1}');
  });

  it("names the assurance only when the outcome asks for one", () => {
    expect(outcomeText({ outcome: "deny", assurance: "none" }, ptBR)).toBe(
      "Negar",
    );
    expect(outcomeText({ outcome: "step_up", assurance: "high" }, enUS)).toBe(
      `${enUS.case.outcome.step_up} · ${enUS.case.assurance.high} assurance`,
    );
    const pix = policyView().use_cases[1]!;
    expect(settingText(pix, "min_confidence", ptBR, "pt-BR")).toMatch(/70\s?%/);
    expect(settingText(pix, "high_value_from_brl", ptBR, "pt-BR")).toMatch(
      /R\$\s1\.000,00/,
    );
    expect(
      settingText(
        policyView().use_cases[0]!,
        "high_value_on_degraded",
        ptBR,
        "pt-BR",
      ),
    ).toBe("Sem regra");
  });
});

describe("PolicyViewer", () => {
  it("shows each use case's bands with the floor, the rules and what the shadow changes", () => {
    render(
      <PolicyViewer overview={policyOverview()} t={ptBR} locale="pt-BR" />,
    );
    expect(
      screen.getByRole("heading", { level: 1, name: "Políticas" }),
    ).toBeInTheDocument();
    expect(screen.getByText(/Somente leitura/)).toBeInTheDocument();
    expect(screen.getByText("policy-v4")).toBeInTheDocument();

    const pix = screen.getByRole("region", { name: "Pix" });
    expect(
      within(pix).getByRole("img", {
        name: "Faixas de score de Pix, de 0 a 100",
      }),
    ).toBeInTheDocument();
    const table = within(pix).getByRole("table", {
      name: "Faixas de score de Pix, de 0 a 100",
    });
    const first = within(table).getAllByRole("row")[1]!;
    expect(first).toHaveTextContent("0–29");
    expect(first).toHaveTextContent("Permitir");
    expect(within(first).getByText("piso")).toBeInTheDocument();
    expect(within(pix).getByText("KYC_REJECTED → Negar")).toBeInTheDocument();
    expect(within(pix).getByText("90")).toBeInTheDocument();

    const shadow = screen.getByRole("region", { name: /sombra policy-v5/ });
    expect(within(shadow).getByRole("table")).toHaveTextContent("30–49");
    expect(
      within(shadow).getByText("Pix · Alto valor a partir de"),
    ).toBeInTheDocument();
    expect(within(shadow).getByText("Entra")).toBeInTheDocument();
    expect(within(shadow).getByText("Sai")).toBeInTheDocument();

    const rules = screen.getByRole("region", {
      name: "Regras gerais da política",
    });
    expect(within(rules).getAllByRole("listitem")).toHaveLength(2);
    // Read-only: nothing on the page records or changes a policy.
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });

  it("says when there is no shadow, or when the shadow decides as the active one", () => {
    const { rerender } = render(
      <PolicyViewer
        overview={policyOverview({ shadow: null, changes: [] })}
        t={enUS}
        locale="en-US"
      />,
    );
    expect(screen.getByText("Shadow").parentElement).toHaveTextContent(
      "ShadowNone",
    );
    expect(
      screen.queryByRole("region", { name: /shadow/ }),
    ).not.toBeInTheDocument();

    rerender(
      <PolicyViewer
        overview={{
          active: policyView(),
          shadow: policyView("policy-v5"),
          changes: [],
        }}
        t={enUS}
        locale="en-US"
      />,
    );
    expect(
      screen.getByText(/The shadow decides as the active one/),
    ).toBeInTheDocument();
  });

  it("says when a version has no policy-wide rules", () => {
    const active = { ...policyView("policy-v1"), rules: [] };
    render(
      <PolicyViewer
        overview={{ active, shadow: null, changes: [] }}
        t={ptBR}
        locale="pt-BR"
      />,
    );
    expect(
      screen.getByText(/Esta versão não tem regras gerais/),
    ).toBeInTheDocument();
  });
});

describe("reaching the policies", () => {
  it("is in both roles' navigation and one `g p` away", () => {
    for (const role of ["analyst", "finops"] as const) {
      expect(navFor(role).flatMap((g) => g.items.map((i) => i.href))).toContain(
        "/policies",
      );
      const press = { key: "p", metaKey: false, ctrlKey: false, altKey: false };
      expect(keyAction(press, { pendingG: true, typing: false, role })).toEqual(
        {
          type: "go",
          href: "/policies",
        },
      );
    }
    expect(
      navFor(null).flatMap((g) => g.items.map((i) => i.href)),
    ).not.toContain("/policies");
  });

  it("asks the API, server side", async () => {
    const fetchImpl = vi.fn(async () => Response.json(policyOverview()));
    const client = createOpsClient(
      { apiUrl: "http://api", operatorKey: "aaop_x_y", timeoutMs: 1000 },
      fetchImpl,
    );
    expect((await getPolicies(client)).active.version).toBe("policy-v4");
    expect(
      fetchImpl.mock.calls.map((call) => String((call as unknown[])[0])),
    ).toEqual(["http://api/ops/policies"]);
  });
});
