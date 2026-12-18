import { act, fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";

import { AnalystDashboard } from "@/components/dashboards/AnalystDashboard";
import { FinopsDashboard } from "@/components/dashboards/FinopsDashboard";
import { DecisionList } from "@/components/decisions/DecisionList";
import { TraceView } from "@/components/decisions/TraceView";
import { Glossary } from "@/components/Glossary";
import { PolicyViewer } from "@/components/policies/PolicyViewer";
import { HelpPanel } from "@/components/HelpPanel";
import { RoleHome } from "@/components/RoleHome";
import { CaseView } from "@/components/reviews/CaseView";
import { ReviewQueue } from "@/components/reviews/ReviewQueue";
import { PageBar } from "@/components/shell/PageBar";
import { Sidebar } from "@/components/shell/Sidebar";
import { ShowbackView } from "@/components/ShowbackView";
import { enUS } from "@/i18n/en-US";
import type { Locale, Messages } from "@/i18n/messages";
import { ptBR } from "@/i18n/pt-BR";
import type { OperatorRole } from "@/lib/ops";
import { GuidedTour, presentSteps, type TourLabels } from "@/tour/GuidedTour";
import { EVENTS } from "@/shortcuts/keys";
import { hasSeen, markSeen } from "@/tour/seen";
import {
  anchorSelector,
  TOUR_VERSION,
  TOURS,
  tourSteps,
  tourStorageKey,
  type TourScreen,
} from "@/tour/tours";

import {
  analystOverview,
  caseDetail,
  caseSummary,
  costExplorer,
  decisionRow,
  decisionTrace,
  finopsOverview,
  LLM,
  OPINION,
  policyOverview,
  SHOWBACK,
} from "./fixtures";

const drive = vi.fn();
const driverFactory = vi.fn<(config: unknown) => { drive: typeof drive }>(() => ({ drive }));
vi.mock("driver.js", () => ({ driver: (config: unknown) => driverFactory(config) }));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ refresh: vi.fn() }),
  usePathname: () => "/",
}));
vi.mock("@/i18n/actions", () => ({ setLocale: vi.fn(async () => {}) }));
vi.mock("@/theme/actions", () => ({ setTheme: vi.fn(async () => {}) }));
vi.mock("@/app/reviews/actions", () => ({
  requestOpinion: vi.fn(async () => ({ error: null })),
  recordVerdict: vi.fn(async () => ({ error: null })),
}));

const NOW = new Date("2026-12-17T13:05:00Z");

/** Each screen as its page renders it, with every optional element present. */
function page(role: OperatorRole, screen: TourScreen, t: Messages, locale: Locale): ReactNode {
  const chrome = (
    <>
      <Sidebar operator={{ operator_id: "op", role }} locale={locale} theme="dark" t={t} />
      <PageBar crumbs={[{ label: t.nav.home }]} tour={{ role, screen }} t={t} />
      <HelpPanel screen={screen} t={t} />
    </>
  );
  const body = {
    home: (
      <RoleHome operator={{ operator_id: "op", role }} t={t}>
        {role === "analyst" ? (
          <AnalystDashboard
            overview={analystOverview()}
            queue={[caseSummary()]}
            now={NOW}
            t={t}
            locale={locale}
          />
        ) : (
          <FinopsDashboard overview={finopsOverview()} showback={SHOWBACK} t={t} locale={locale} />
        )}
      </RoleHome>
    ),
    reviews: (
      <ReviewQueue cases={[caseSummary()]} now={NOW} recorded={null} t={t} locale={locale} />
    ),
    case: (
      <CaseView
        detail={caseDetail({ opinion: OPINION })}
        history={null}
        queue={[caseSummary()]}
        recorded={null}
        operatorId="op"
        now={NOW}
        keys={{ opinion: "k-opinion-01", verdict: "k-verdict-01" }}
        t={t}
        locale={locale}
      />
    ),
    showback: (
      <ShowbackView
        data={SHOWBACK}
        llm={LLM}
        costs={costExplorer()}
        currentPeriod="2026-12"
        t={t}
        locale={locale}
      />
    ),
    decisions: (
      <DecisionList
        page={{ items: [decisionRow()], limit: 50, next_before: null }}
        filters={{}}
        now={NOW}
        t={t}
        locale={locale}
      />
    ),
    trace: <TraceView trace={decisionTrace()} t={t} locale={locale} />,
    policies: <PolicyViewer overview={policyOverview()} t={t} locale={locale} />,
  }[screen];
  return (
    <>
      {chrome}
      {body}
    </>
  );
}

const CASES = (Object.keys(TOURS) as OperatorRole[]).flatMap((role) =>
  (Object.keys(TOURS[role]) as TourScreen[]).map((screen) => [role, screen] as const),
);

describe("tour definitions", () => {
  it("cover both roles and every screen of each", () => {
    expect(CASES).toEqual([
      ["analyst", "home"],
      ["analyst", "reviews"],
      ["analyst", "case"],
      ["analyst", "decisions"],
      ["analyst", "trace"],
      ["analyst", "policies"],
      ["finops", "home"],
      ["finops", "showback"],
      ["finops", "decisions"],
      ["finops", "trace"],
      ["finops", "policies"],
    ]);
  });

  it.each(CASES)("%s/%s: every anchor is on the page", (role, screen) => {
    for (const [t, locale] of [
      [ptBR, "pt-BR"],
      [enUS, "en-US"],
    ] as const) {
      const { container, unmount } = render(page(role, screen, t, locale));
      for (const step of TOURS[role][screen] ?? []) {
        if (!step.anchor) continue;
        expect(container.querySelector(anchorSelector(step.anchor)), `${step.id} → ${step.anchor}`)
          .not.toBeNull();
      }
      unmount();
    }
  });

  it.each(CASES)("%s/%s: every step has its text in both languages", (role, screen) => {
    const pt = tourSteps(role, screen, ptBR);
    const en = tourSteps(role, screen, enUS);
    expect(pt).toHaveLength(en.length);
    pt.forEach((step, index) => {
      expect(step.title && step.body).toBeTruthy();
      expect(en[index]!.title && en[index]!.body).toBeTruthy();
      expect(en[index]!.anchor).toBe(step.anchor);
    });
  });

  it("opens with a welcome for each role and keys the seen flag by version", () => {
    expect(tourSteps("analyst", "home", ptBR)[0]).toMatchObject({
      anchor: null,
      title: "Boas-vindas, analista de fraude",
    });
    expect(tourSteps("finops", "home", enUS)[0]!.title).toBe("Welcome, FinOps");
    expect(tourSteps("finops", "case", ptBR)).toEqual([]);
    expect(tourStorageKey("finops", "showback")).toBe(`aao.tour.v${TOUR_VERSION}.finops.showback`);
  });

  it("says, in each tour, what the product decided", () => {
    const text = (role: OperatorRole, screen: TourScreen) =>
      tourSteps(role, screen, ptBR).map((step) => step.body).join(" ");
    expect(text("analyst", "reviews")).toContain("30 minutos");
    expect(text("analyst", "case")).toMatch(/Quem decide é você/);
    expect(text("analyst", "case")).toMatch(/id de operador/);
    expect(text("finops", "showback")).toMatch(/quem disparou a consulta/);
    expect(text("finops", "showback")).toContain("price_version");
    expect(text("finops", "showback")).toMatch(/80% e 100%/);
    expect(text("finops", "showback")).toContain("CSV");
    expect(text("finops", "showback")).toMatch(/LLM/);
    expect(text("finops", "showback")).toMatch(/linha reta/);
    expect(text("analyst", "policies")).toMatch(/CLI, com um aprovador nomeado/);
    expect(text("finops", "policies")).toBe(text("analyst", "policies"));
    expect(text("analyst", "trace")).toMatch(/estimativa/);
    expect(text("analyst", "decisions")).toMatch(/URL/);
  });
});

describe("seen flags", () => {
  it("survive a storage that refuses", () => {
    const broken = {
      getItem: () => {
        throw new Error("denied");
      },
      setItem: () => {
        throw new Error("quota");
      },
    } as unknown as Storage;
    expect(hasSeen("k", broken)).toBe(false);
    expect(() => markSeen("k", broken)).not.toThrow();
    expect(hasSeen("k", undefined)).toBe(false);
  });

  it("are kept per key", () => {
    localStorage.clear();
    markSeen("a");
    expect(hasSeen("a")).toBe(true);
    expect(hasSeen("b")).toBe(false);
  });
});

const LABELS: TourLabels = {
  start: "Guided tour",
  startLabel: "Open the guided tour of this screen",
  next: "Next",
  prev: "Previous",
  done: "Done",
  close: "Skip the tour",
  progress: "{{current}} of {{total}}",
};

const STEPS = [
  { anchor: null, optional: false, title: "Welcome", body: "Intro" },
  { anchor: "here", optional: false, title: "Here", body: "On the page" },
  { anchor: "absent", optional: true, title: "Absent", body: "Not on the page" },
  { anchor: "gone", optional: false, title: "Gone", body: "Required, missing" },
];

type Config = {
  steps: { element?: Element; popover: { title: string } }[];
  onDestroyed: () => void;
  [key: string]: unknown;
};
const lastConfig = () => driverFactory.mock.calls.at(-1)![0] as Config;

describe("GuidedTour", () => {
  beforeEach(() => {
    localStorage.clear();
    drive.mockClear();
    driverFactory.mockClear();
    vi.useFakeTimers();
  });
  afterEach(() => vi.useRealTimers());

  function mount() {
    return render(
      <>
        <div data-tour="here">target</div>
        <GuidedTour storageKey="tour-key" steps={STEPS} labels={LABELS} />
      </>,
    );
  }

  it("opens by itself on the first visit, with the steps on the page", () => {
    mount();
    expect(driverFactory).not.toHaveBeenCalled();
    act(() => vi.advanceTimersByTime(400));
    expect(drive).toHaveBeenCalledOnce();
    const config = lastConfig();
    expect(config.steps.map((step) => step.popover.title)).toEqual(["Welcome", "Here", "Gone"]);
    expect(config.steps[0]!.element).toBeUndefined();
    expect(config.steps[1]!.element).toBe(screen.getByText("target"));
    expect(config.steps[2]!.element).toBeUndefined(); // centered rather than lost
    expect(config).toMatchObject({
      allowKeyboardControl: true,
      showProgress: true,
      progressText: "{{current}} of {{total}}",
      nextBtnText: "Next",
      prevBtnText: "Previous",
      doneBtnText: "Done",
      closeBtnLabel: "Skip the tour",
    });
  });

  it("is marked seen when finished or skipped, and does not open again", () => {
    const first = mount();
    act(() => vi.advanceTimersByTime(400));
    expect(hasSeen("tour-key")).toBe(false);
    act(() => lastConfig().onDestroyed());
    expect(hasSeen("tour-key")).toBe(true);
    first.unmount();

    driverFactory.mockClear();
    mount();
    act(() => vi.advanceTimersByTime(1000));
    expect(driverFactory).not.toHaveBeenCalled();
  });

  it("replays from its button", () => {
    markSeen("tour-key");
    mount();
    fireEvent.click(screen.getByRole("button", { name: "Open the guided tour of this screen" }));
    expect(drive).toHaveBeenCalledOnce();
  });

  it("does nothing when no step is on the page", () => {
    expect(presentSteps([STEPS[2]!])).toEqual([]);
    render(<GuidedTour storageKey="other" steps={[STEPS[2]!]} labels={LABELS} />);
    act(() => vi.advanceTimersByTime(400));
    expect(driverFactory).not.toHaveBeenCalled();
  });
});

describe("PageBar", () => {
  it("offers the tour only where the screen has one, and the shortcuts everywhere", () => {
    const tourButton = (name: string) => screen.queryByRole("button", { name });
    const { unmount } = render(
      <PageBar crumbs={[{ label: "Showback" }]} tour={{ role: "finops", screen: "showback" }} t={ptBR} />,
    );
    expect(tourButton("Abrir o tour guiado desta tela")).toBeInTheDocument();
    expect(tourButton("Atalhos de teclado")).toBeInTheDocument();
    unmount();
    const glossary = render(<PageBar crumbs={[{ label: "Glossary" }]} t={enUS} />);
    expect(tourButton("Open the guided tour of this screen")).not.toBeInTheDocument();
    expect(tourButton("Keyboard shortcuts")).toBeInTheDocument();
    glossary.unmount();
    render(<PageBar crumbs={[{ label: "x" }]} tour={{ role: "finops", screen: "case" }} t={enUS} />);
    expect(tourButton("Open the guided tour of this screen")).not.toBeInTheDocument();
  });

  it("opens the tour when asked by the t shortcut or the palette", () => {
    render(<PageBar crumbs={[{ label: "Showback" }]} tour={{ role: "finops", screen: "showback" }} t={ptBR} />);
    drive.mockClear();
    act(() => {
      window.dispatchEvent(new Event(EVENTS.tour));
    });
    expect(drive).toHaveBeenCalledOnce();
  });
});

describe("help", () => {
  it("explains the screen and links to the glossary", () => {
    render(<HelpPanel screen="case" t={enUS} />);
    expect(screen.getByText("How it works")).toBeInTheDocument();
    expect(screen.getByText(/Reading a case never calls the LLM/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "See the glossary" })).toHaveAttribute("href", "/glossary");
  });

  it("has the same number of points in both languages", () => {
    for (const screenId of Object.keys(ptBR.help.screens) as TourScreen[]) {
      expect(enUS.help.screens[screenId]).toHaveLength(ptBR.help.screens[screenId].length);
    }
  });

  it("defines every term in the glossary", () => {
    render(<Glossary t={ptBR} />);
    expect(screen.getByRole("heading", { name: "Glossário" })).toBeInTheDocument();
    const terms = Object.keys(ptBR.glossary.terms);
    expect(screen.getAllByRole("term")).toHaveLength(terms.length);
    expect(screen.getByText("price_version")).toBeInTheDocument();
    expect(screen.getByText(/PIX_REVIEW_EXPIRED/)).toBeInTheDocument();
  });
});
