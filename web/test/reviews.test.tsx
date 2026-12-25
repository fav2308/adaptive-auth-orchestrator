import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { CaseView } from "@/components/reviews/CaseView";
import { ReviewQueue } from "@/components/reviews/ReviewQueue";
import { enUS } from "@/i18n/en-US";
import { ptBR } from "@/i18n/pt-BR";
import { reasonText } from "@/i18n/reason-codes";
import { deadlineOf } from "@/lib/deadline";
import { formatRelative } from "@/lib/format";

import { caseDetail, caseSummary, EVENT_ID, OPINION, OTHER_EVENT_ID } from "./fixtures";

vi.mock("@/app/reviews/actions", () => ({
  requestOpinion: vi.fn(async () => ({ error: null })),
  recordVerdict: vi.fn(async () => ({ error: null })),
}));

const NOW = new Date("2026-12-17T13:05:00Z");
const KEYS = { opinion: "key-opinion-0001", verdict: "key-verdict-0001" };

describe("deadlines", () => {
  it("formats the time left or past in each language", () => {
    expect(formatRelative("2026-12-17T13:30:00Z", NOW, "pt-BR")).toBe("em 25 minutos");
    expect(formatRelative("2026-12-17T13:30:00Z", NOW, "en-US")).toBe("in 25 minutes");
    expect(formatRelative("2026-12-17T11:00:00Z", NOW, "en-US")).toBe("2 hours ago");
    expect(formatRelative("2026-12-15T13:05:00Z", NOW, "pt-BR")).toBe("anteontem");
    expect(formatRelative("2026-12-17T13:05:20Z", NOW, "en-US")).toBe("this minute");
  });

  it("follows the API on whether the deadline passed", () => {
    expect(deadlineOf(null, false, NOW, "en-US", enUS)).toEqual({ state: "none", text: "No deadline" });
    expect(deadlineOf("2026-12-17T13:30:00Z", false, NOW, "en-US", enUS)).toEqual({
      state: "due",
      text: "due in 25 minutes",
    });
    // A drifting clock does not contradict the API: passed is what the API says.
    expect(deadlineOf("2026-12-17T13:06:00Z", true, NOW, "pt-BR", ptBR).state).toBe("passed");
  });
});

describe("reason codes", () => {
  it("uses the API glossary in Portuguese and the translation in English", () => {
    const glossary = { NEW_ACCOUNT_PIX_LIMIT: "texto da API" };
    expect(reasonText("NEW_ACCOUNT_PIX_LIMIT", "pt-BR", glossary)).toBe("texto da API");
    expect(reasonText("NEW_ACCOUNT_PIX_LIMIT", "en-US", glossary)).toMatch(/^Recently opened/);
    expect(reasonText("FUTURE_CODE", "en-US", { FUTURE_CODE: "novo" })).toBe("novo");
    expect(reasonText("FUTURE_CODE", "pt-BR", {})).toBe("FUTURE_CODE");
  });
});


describe("ReviewQueue", () => {
  const cases = [
    caseSummary(),
    caseSummary({
      event_id: OTHER_EVENT_ID,
      use_case: "login",
      review_deadline: null,
      reason_codes: ["DEVICE_NEW", "GEO_IMPOSSIBLE"],
      opinion: OPINION,
    }),
  ];

  it("lists cases with deadline, reasons and the agent's suggestion", () => {
    render(<ReviewQueue cases={cases} now={NOW} recorded={null} t={ptBR} locale="pt-BR" />);
    const rows = within(screen.getByRole("table", { name: "Fila de revisão" })).getAllByRole("row");
    expect(rows).toHaveLength(3);
    expect(within(rows[1]!).getByRole("link")).toHaveAttribute("href", `/reviews/${EVENT_ID}`);
    expect(within(rows[1]!).getByRole("link")).toHaveAttribute("data-row-link");
    expect(within(rows[1]!).getByText("vence em 25 minutos")).toBeInTheDocument();
    expect(within(rows[1]!).getByText("Sem parecer")).toBeInTheDocument();
    expect(within(rows[2]!).getByText("Sem prazo")).toBeInTheDocument();
    expect(within(rows[2]!).getByText("GEO_IMPOSSIBLE")).toBeInTheDocument();
    expect(within(rows[2]!).getByText(/Fraude · Média/)).toBeInTheDocument();
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });

  it("sums up the queue: how many, how many against the clock, how many with an opinion", () => {
    const late = caseSummary({
      event_id: "9a8b7c6d-0000-4000-8000-000000000003",
      review_deadline: "2026-12-17T12:05:00Z",
      deadline_passed: true,
    });
    render(<ReviewQueue cases={[...cases, late]} now={NOW} recorded={null} t={enUS} locale="en-US" />);
    const stats = screen.getByText("In the queue").closest("dl")!;
    const value = (label: string) => within(stats).getByText(label).nextElementSibling?.textContent;
    expect(stats).toHaveAccessibleName("Queue summary");
    expect(value("In the queue")).toBe("3");
    expect(value("Deadline running")).toBe("1");
    expect(value("Deadline passed")).toBe("1");
    expect(value("With agent opinion")).toBe("1");
    const rows = within(screen.getByRole("table", { name: "Review queue" })).getAllByRole("row");
    expect(rows[1]).toHaveClass("row--due");
    expect(rows[3]).toHaveClass("row--passed");
  });

  it("shows a passed deadline in English", () => {
    const late = caseSummary({ review_deadline: "2026-12-17T12:05:00Z", deadline_passed: true });
    render(<ReviewQueue cases={[late]} now={NOW} recorded={null} t={enUS} locale="en-US" />);
    expect(screen.getByText("Passed 1 hour ago")).toHaveClass("deadline--passed");
  });

  it("is empty when nothing waits and confirms a recorded verdict", () => {
    const { rerender } = render(
      <ReviewQueue cases={[]} now={NOW} recorded={{ eventId: EVENT_ID, late: false }} t={enUS} locale="en-US" />,
    );
    expect(screen.getByText("No case is waiting for a verdict.")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("Verdict recorded for event 3f1c2a9e.");
    rerender(
      <ReviewQueue cases={[]} now={NOW} recorded={{ eventId: EVENT_ID, late: true }} t={enUS} locale="en-US" />,
    );
    expect(screen.getByRole("status")).toHaveTextContent(/after the deadline/);
  });
});

describe("CaseView", () => {
  function renderCase(detail = caseDetail(), locale: "pt-BR" | "en-US" = "pt-BR") {
    const t = locale === "pt-BR" ? ptBR : enUS;
    return render(
      <CaseView
        detail={detail}
        history={null}
        queue={null}
        recorded={null}
        operatorId="ana"
        now={NOW}
        keys={KEYS}
        t={t}
        locale={locale}
      />,
    );
  }

  it("shows the facts, the reasons and a held Pix's deadline", () => {
    renderCase();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("3f1c2a9e");
    expect(screen.getByText(/Pix retido: o veredito precisa chegar até/)).toBeInTheDocument();
    const facts = screen.getByRole("region", { name: "Fatos da decisão" });
    expect(within(facts).getByText("Revisão manual")).toBeInTheDocument();
    expect(within(facts).getByText("Alta")).toBeInTheDocument();
    expect(within(facts).getByText(/R\$\s1\.500,00/)).toBeInTheDocument();
    expect(within(facts).getByText("policy-v4")).toBeInTheDocument();
    expect(screen.getByText(/o Pix fica retido para revisão manual/)).toBeInTheDocument();
    expect(screen.getByText(/new_device/)).toBeInTheDocument();
    expect(screen.getByText("Indisponível")).toBeInTheDocument();
  });

  it("marks a demo-scenario case DEMO, with why, and a real one not", () => {
    const base = caseDetail();
    const { unmount } = renderCase({ ...base, facts: { ...base.facts, app_scenario: "sim_swap" } });
    const badge = screen.getByTestId("demo-badge");
    expect(badge).toHaveTextContent("DEMO · sim_swap");
    expect(screen.getByRole("note")).toHaveTextContent(/painel de demonstração.*fora do aprendizado/);
    unmount();
    renderCase();
    expect(screen.queryByTestId("demo-badge")).not.toBeInTheDocument();
  });

  it("shows the customer's CPF masked only, and nothing when none was sent", () => {
    const { unmount } = renderCase({ ...caseDetail(), masked_cpf: "***.055.433-**" });
    expect(screen.getByTestId("case-cpf")).toHaveTextContent("***.055.433-**");
    expect(screen.getByTitle(/ninguém vê o número inteiro/)).toHaveTextContent("CPF");
    unmount();
    renderCase();
    expect(screen.queryByTestId("case-cpf")).not.toBeInTheDocument();
  });

  it("offers to ask the agent when there is no opinion, with a server-made key", () => {
    const { container } = renderCase();
    expect(screen.getByRole("button", { name: "Pedir parecer ao agente" })).toBeInTheDocument();
    const keys = [...container.querySelectorAll<HTMLInputElement>('input[name="idempotencyKey"]')];
    expect(keys.map((input) => input.value)).toEqual([KEYS.opinion, KEYS.verdict]);
  });

  it("shows the opinion as a suggestion and never preselects the verdict", async () => {
    renderCase(caseDetail({ opinion: OPINION }), "en-US");
    const opinion = screen.getByRole("region", { name: "Agent opinion" });
    expect(within(opinion).getByText("It is a suggestion with evidence. You decide.")).toBeInTheDocument();
    expect(within(opinion).getByText("Fraud")).toBeInTheDocument();
    expect(within(opinion).getByText("History")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Ask the agent/ })).not.toBeInTheDocument();

    const radios = screen.getAllByRole("radio");
    expect(radios.every((radio) => !(radio as HTMLInputElement).checked)).toBe(true);
    expect(radios[0]).toBeRequired();
    expect(radios.map((radio) => radio.getAttribute("data-hotkey"))).toEqual(["1", "2", "3"]);
    // The agent's pick is marked, not chosen: only on its own option.
    expect(screen.getAllByText("Agent's suggestion")).toHaveLength(1);
    expect(screen.getByRole("radio", { name: /Fraud.*Agent's suggestion/ })).not.toBeChecked();
    await userEvent.click(screen.getByRole("radio", { name: /Legitimate/ }));
    const verdict = screen.getByRole("region", { name: "Your verdict" });
    expect(within(verdict).getByRole("status")).toHaveTextContent("Different from the agent's recommendation");
    await userEvent.click(screen.getByRole("radio", { name: /Fraud/ }));
    expect(within(verdict).getByRole("status")).toHaveTextContent("Same as the agent's recommendation");
    expect(screen.getByText(/recorded with your operator id \(ana\)/)).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: /Notes/ })).toHaveAttribute("maxlength", "1000");
  });

  it("is a desk: the queue beside the case, the verdict just recorded, the next case offered", () => {
    render(
      <CaseView
        detail={caseDetail()}
        history={null}
        queue={[caseSummary(), caseSummary({ event_id: OTHER_EVENT_ID })]}
        recorded={{ eventId: OTHER_EVENT_ID, late: false }}
        operatorId="ana"
        now={NOW}
        keys={KEYS}
        t={ptBR}
        locale="pt-BR"
      />,
    );
    const rail = screen.getByRole("navigation", { name: "Casos na fila" });
    expect(within(rail).getAllByRole("link")[0]).toHaveAttribute("aria-current", "page");
    expect(screen.getByText("Veredito registrado para o evento 8a7b6c5d.")).toBeInTheDocument();
    expect(screen.getByRole("checkbox", { name: /próximo caso/ })).toHaveAttribute(
      "value",
      OTHER_EVENT_ID,
    );
    expect(screen.getByRole("timer")).toHaveTextContent("25:00");
    expect(screen.getByText(/Histórico indisponível agora/)).toBeInTheDocument();
  });

  it("warns that a late verdict does not release the Pix", () => {
    renderCase(caseDetail({ review_deadline: "2026-12-17T12:00:00Z", deadline_passed: true }), "en-US");
    expect(screen.getByRole("alert")).toHaveTextContent(/does not release the Pix/);
  });

  it("translates reasons in English and shows a cached explanation", () => {
    const detail = caseDetail({ review_deadline: null });
    detail.explanation = {
      summary: "Resumo",
      factors: [{ reason_code: "NEW_ACCOUNT_PIX_LIMIT", text: "Fator" }],
      next_step: "Próximo passo",
    };
    renderCase(detail, "en-US");
    expect(screen.getByText(/^Recently opened account with Pix above/)).toBeInTheDocument();
    expect(screen.getByText("Resumo")).toBeInTheDocument();
    expect(screen.queryByText(/No explanation was generated/)).not.toBeInTheDocument();
    expect(document.querySelector("[data-tour=case-deadline]")).toBeNull();
  });
});
