import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { CaseRail, nextCaseId } from "@/components/reviews/CaseRail";
import { CustomerHistory } from "@/components/reviews/CustomerHistory";
import { policyCodes, ScorePanel } from "@/components/reviews/ScorePanel";
import { clockText, SlaClock, slaState } from "@/components/reviews/SlaClock";
import { VerdictForm } from "@/components/reviews/VerdictForm";
import { enUS } from "@/i18n/en-US";
import { ptBR } from "@/i18n/pt-BR";
import { createOpsClient, getCaseHistory } from "@/lib/ops";
import { recordedFrom } from "@/lib/recorded";
import type { CaseHistory, ScoreBreakdown } from "@/lib/types";

import { caseDetail, caseSummary, EVENT_ID, OTHER_EVENT_ID } from "./fixtures";

vi.mock("@/app/reviews/actions", () => ({
  requestOpinion: vi.fn(async () => ({ error: null })),
  recordVerdict: vi.fn(async () => ({ error: null })),
}));

const NOW = new Date("2026-12-17T13:05:00Z");
const THIRD_ID = "1c2d3e4f-5a6b-4c7d-8e9f-0a1b2c3d4e5f";

const BREAKDOWN: ScoreBreakdown = {
  scorer_version: "rules-v1",
  contributions: [
    { reason_code: "DEVICE_ROOTED", points: 25 },
    { reason_code: "NEW_DEVICE", points: 10 },
  ],
  raw_total: 35,
  score: 35,
  cap: 100,
  capped: false,
};

const HISTORY: CaseHistory = {
  items: [
    {
      event_id: OTHER_EVENT_ID,
      decided_at: "2026-12-17T12:05:00Z",
      consumer_id: "pix-app",
      use_case: "pix",
      channel: "app",
      value_brl: "300.00",
      outcome: "manual_review",
      score: 55,
      reason_codes: ["NEW_DEVICE"],
      same_device: true,
      verdict: "fraud",
    },
    {
      event_id: THIRD_ID,
      decided_at: "2026-12-16T13:05:00Z",
      consumer_id: "web-login",
      use_case: "login",
      channel: "web",
      value_brl: null,
      outcome: "allow",
      score: 5,
      reason_codes: [],
      same_device: false,
      verdict: null,
    },
  ],
  summary: { decisions: 2, by_outcome: { manual_review: 1, allow: 1 }, verdicts: { fraud: 1 }, devices: 2 },
  limit: 2,
  truncated: true,
};

describe("SLA clock", () => {
  afterEach(() => vi.useRealTimers());

  it("knows when the deadline is near or passed, and the API's word wins", () => {
    const deadline = "2026-12-17T13:30:00Z";
    expect(slaState(deadline, Date.parse("2026-12-17T13:20:00Z"), false)).toBe("due");
    expect(slaState(deadline, Date.parse("2026-12-17T13:26:00Z"), false)).toBe("urgent");
    expect(slaState(deadline, Date.parse("2026-12-17T13:30:00Z"), false)).toBe("passed");
    expect(slaState(deadline, Date.parse("2026-12-17T13:00:00Z"), true)).toBe("passed");
    expect(clockText(65_000)).toBe("1:05");
    expect(clockText(-3_725_000)).toBe("1:02:05");
  });

  it("counts down every second and says once when it turns urgent", () => {
    vi.useFakeTimers();
    vi.setSystemTime(Date.parse("2026-12-17T13:24:58Z"));
    render(
      <SlaClock
        deadline="2026-12-17T13:30:00Z"
        passed={false}
        now="2026-12-17T13:24:58Z"
        t={ptBR}
        locale="pt-BR"
      />,
    );
    expect(screen.getByRole("timer")).toHaveTextContent("5:02");
    expect(screen.getByRole("status")).toHaveTextContent("");
    act(() => vi.advanceTimersByTime(3000));
    expect(screen.getByRole("timer")).toHaveTextContent("4:59");
    expect(screen.getByRole("status")).toHaveTextContent("Faltam menos de 5 minutos");
  });

  it("shows how late a passed deadline is, as an alert", () => {
    render(
      <SlaClock
        deadline="2026-12-17T13:00:00Z"
        passed
        now="2026-12-17T13:05:00Z"
        t={enUS}
        locale="en-US"
      />,
    );
    expect(screen.getByText("overdue by")).toBeInTheDocument();
    expect(screen.getByRole("timer")).toHaveTextContent("5:00");
    expect(screen.getByRole("alert")).toHaveTextContent(/does not release the Pix/);
  });
});

describe("ScorePanel", () => {
  it("shows each rule's points and the policy's rules apart", () => {
    const detail = caseDetail();
    detail.facts.score = 35;
    detail.facts.reason_codes = ["DEVICE_ROOTED", "NEW_DEVICE", "NEW_ACCOUNT_PIX_LIMIT"];
    expect(policyCodes(detail.facts, BREAKDOWN)).toEqual(["NEW_ACCOUNT_PIX_LIMIT"]);
    render(<ScorePanel facts={detail.facts} breakdown={BREAKDOWN} t={ptBR} locale="pt-BR" />);
    const panel = screen.getByRole("region", { name: "Por que o score é 35" });
    const items = within(panel).getAllByRole("listitem");
    expect(items.map((item) => item.textContent)).toEqual([
      expect.stringMatching(/DEVICE_ROOTED.*\+25 pts/),
      expect.stringMatching(/NEW_DEVICE.*\+10 pts/),
    ]);
    expect(within(panel).getByText(/Soma das regras: 35 pontos/)).toBeInTheDocument();
    expect(within(panel).getByRole("heading", { name: "Regras da política" })).toBeInTheDocument();
    expect(within(panel).getByText("NEW_ACCOUNT_PIX_LIMIT")).toBeInTheDocument();
    expect(within(panel).getByRole("img", { name: "Composição do score" })).toBeInTheDocument();
  });

  it("says when the sum was capped", () => {
    const capped = { ...BREAKDOWN, raw_total: 120, score: 100, capped: true };
    capped.contributions = [{ reason_code: "DEVICE_ROOTED", points: 120 }];
    const detail = caseDetail();
    detail.facts.reason_codes = ["DEVICE_ROOTED"];
    render(<ScorePanel facts={detail.facts} breakdown={capped} t={enUS} locale="en-US" />);
    expect(screen.getByText(/the score stayed at 100/)).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Policy rules" })).not.toBeInTheDocument();
  });

  it("never guesses: without a breakdown, the recorded reasons stand alone", () => {
    const { facts } = caseDetail();
    expect(policyCodes(facts, null)).toEqual([]);
    render(<ScorePanel facts={facts} breakdown={null} t={enUS} locale="en-US" />);
    expect(screen.getByText(/cannot be broken down exactly/)).toBeInTheDocument();
    expect(screen.getByText("NEW_ACCOUNT_PIX_LIMIT")).toBeInTheDocument();
    expect(screen.queryByRole("img")).not.toBeInTheDocument();
  });
});

describe("CustomerHistory", () => {
  it("lists earlier decisions with verdicts and a summary, without ids of the customer", () => {
    const { container } = render(
      <CustomerHistory history={HISTORY} now={NOW} t={ptBR} locale="pt-BR" />,
    );
    const rows = within(screen.getByRole("table")).getAllByRole("row");
    expect(rows).toHaveLength(3);
    expect(rows[1]).toHaveTextContent(/pix · app.*R\$\s300,00.*Revisão manual.*55.*Mesmo.*Fraude/);
    expect(rows[2]).toHaveTextContent(/login · web.*—.*Permitir.*5.*Outro/);
    expect(screen.getByText("Vereditos de fraude").parentElement).toHaveClass("mini-kpis--danger");
    expect(screen.getByText("Mostrando as 2 decisões mais recentes.")).toBeInTheDocument();
    expect(container.textContent).not.toMatch(/subj-|dev-/);
  });

  it("says when there is no history, and when it could not be read", () => {
    const empty = { ...HISTORY, items: [], truncated: false };
    const { rerender } = render(<CustomerHistory history={empty} now={NOW} t={enUS} locale="en-US" />);
    expect(screen.getByText(/first decision/)).toBeInTheDocument();
    rerender(<CustomerHistory history={null} now={NOW} t={enUS} locale="en-US" />);
    expect(screen.getByText(/History is unavailable right now/)).toBeInTheDocument();
  });
});

describe("queue rail and next case", () => {
  const queue = [
    caseSummary(),
    caseSummary({ event_id: OTHER_EVENT_ID, deadline_passed: true, review_deadline: "2026-12-17T12:00:00Z" }),
    caseSummary({ event_id: THIRD_ID, review_deadline: null }),
  ];

  it("goes to the case after this one, wrapping around, and to none when alone", () => {
    expect(nextCaseId(queue, EVENT_ID)).toBe(OTHER_EVENT_ID);
    expect(nextCaseId(queue, THIRD_ID)).toBe(EVENT_ID);
    expect(nextCaseId(queue, "not-in-queue")).toBe(EVENT_ID);
    expect(nextCaseId([caseSummary()], EVENT_ID)).toBeNull();
    expect(nextCaseId([], EVENT_ID)).toBeNull();
  });

  it("marks the open case and each case's deadline", () => {
    render(<CaseRail cases={queue} current={OTHER_EVENT_ID} now={NOW} t={ptBR} locale="pt-BR" />);
    const rail = screen.getByRole("navigation", { name: "Casos na fila" });
    const links = within(rail).getAllByRole("link");
    expect(links).toHaveLength(3);
    expect(links[1]).toHaveAttribute("aria-current", "page");
    expect(links[1]).toHaveClass("rail__item--passed");
    expect(links[0]).not.toHaveAttribute("aria-current");
    expect(links.every((link) => link.hasAttribute("data-row-link"))).toBe(true);
    expect(within(rail).getByText("3 na fila")).toBeInTheDocument();
  });
});

describe("VerdictForm", () => {
  function renderForm(next: string | null = OTHER_EVENT_ID) {
    return render(
      <VerdictForm
        eventId={EVENT_ID}
        idempotencyKey="key-verdict-0001"
        operatorId="ana"
        recommendation="fraud"
        nextEventId={next}
        t={enUS}
      />,
    );
  }

  it("asks to choose before it asks to confirm", async () => {
    renderForm();
    await userEvent.click(screen.getByRole("button", { name: /Review and record/ }));
    expect(screen.getByRole("alert")).toHaveTextContent("Choose a verdict.");
    expect(document.querySelector("dialog[open]")).toBeNull();
  });

  it("records only from the confirmation, which says what will be recorded", async () => {
    renderForm();
    await userEvent.click(screen.getByRole("radio", { name: /Legitimate/ }));
    await userEvent.type(screen.getByRole("textbox", { name: /Notes/ }), "checked");
    const review = screen.getByRole("button", { name: /Review and record/ });
    expect(review).toHaveAttribute("type", "button");
    expect(review).toHaveAttribute("data-hotkey", "mod+Enter");
    await userEvent.click(review);
    const dialog = document.querySelector("dialog[open]") as HTMLElement;
    expect(dialog).not.toBeNull();
    expect(dialog).toHaveTextContent("Record Legitimate for case 3f1c2a9e?");
    expect(dialog).toHaveTextContent("With notes (7 characters).");
    expect(dialog).toHaveTextContent("It differs from the agent's recommendation (Fraud).");
    const confirm = within(dialog).getByRole("button", { name: "Confirm and record" });
    expect(confirm).toHaveAttribute("type", "submit");

    await userEvent.click(within(dialog).getByRole("button", { name: "Back" }));
    expect(document.querySelector("dialog[open]")).toBeNull();
  });

  it("offers the next case, on by default, only when there is one", () => {
    const { unmount } = renderForm();
    const next = screen.getByRole("checkbox", { name: /open the next case/ });
    expect(next).toBeChecked();
    expect(next).toHaveAttribute("value", OTHER_EVENT_ID);
    unmount();
    renderForm(null);
    expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
  });
});

describe("BFF", () => {
  it("reads the history of a case with a bounded limit", async () => {
    const fetchImpl = vi.fn<typeof fetch>(async () => Response.json(HISTORY));
    const client = createOpsClient(
      { apiUrl: "http://api:8000", operatorKey: "aaop_test0000_synthetic-not-secret-0000000000", timeoutMs: 1000 },
      fetchImpl,
    );
    expect(await getCaseHistory(EVENT_ID, client, 10)).toEqual(HISTORY);
    expect(String(fetchImpl.mock.calls[0]![0])).toBe(
      `http://api:8000/ops/reviews/${EVENT_ID}/history?limit=10`,
    );
  });

  it("only trusts a well-formed recorded verdict in the URL", () => {
    expect(recordedFrom({ recorded: EVENT_ID, late: "1" })).toEqual({ eventId: EVENT_ID, late: true });
    expect(recordedFrom({ recorded: EVENT_ID })).toEqual({ eventId: EVENT_ID, late: false });
    expect(recordedFrom({ recorded: "<script>" })).toBeNull();
    expect(recordedFrom({ recorded: [EVENT_ID] })).toBeNull();
  });
});
