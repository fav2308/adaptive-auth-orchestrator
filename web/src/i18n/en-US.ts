import type { Messages } from "./pt-BR";

/** US English. Typed against the reference dictionary: a missing or extra key fails the build. */
export const enUS: Messages = {
  app: {
    title: "Adaptive Auth Orchestrator",
    subtitle: "Operator dashboard",
    syntheticNotice: "SYNTHETIC data. No real personal data.",
  },
  language: {
    label: "Language",
    switchTo: "Switch to Portuguese",
  },
  operator: {
    signedAs: "Operator {operator}",
    role: {
      analyst: "Fraud analyst",
      finops: "FinOps",
    },
  },
  nav: {
    label: "Navigation",
    home: "Home",
    showback: "Showback",
  },
  showback: {
    title: "Showback",
    intro:
      "Recorded cost of every cost center in the month. Each amount was frozen with the price version in force at the event; shared enrichment cost belongs to whoever triggered the query.",
    period: {
      label: "Month",
      previous: "Previous month",
      next: "Next month",
      current: "Current month",
    },
    exportCsv: "Export CSV",
    totals: {
      spent: "Spent this month",
      budget: "Total budget",
      centers: "Cost centers",
    },
    matrix: {
      title: "By cost center and category",
      costCenter: "Cost center",
      total: "Total",
    },
    category: {
      factor: "Factors",
      enrichment: "Enrichment",
      llm: "LLM",
    },
    useCase: {
      login: "Login",
      pix: "Pix",
      credit_request: "Credit request",
      profile_change: "Profile change",
    },
    budget: {
      title: "Budgets",
      consumed: "{pct}% of {budget}",
      noBudget: "No budget set",
      remaining: "{amount} left",
      exceeded: "Over budget by {amount}",
      status: {
        none: "No budget",
        ok: "Within budget",
        warning: "Warning: past 80%",
        over: "Over budget",
      },
      alert: "{threshold}% alert on {at}",
      unregistered: "No active consumer",
    },
    lines: {
      summary: "Detail by consumer and item ({count})",
      consumer: "Consumer",
      useCase: "Use case",
      category: "Category",
      item: "Item",
      provider: "Provider",
      priceVersion: "Price version",
      events: "Events",
      total: "Total",
      overBudget: "Over budget",
      empty: "No cost recorded this month.",
    },
    empty: "No cost center this month.",
  },
  llm: {
    title: "LLM cost by agent",
    note: "Agent runs counted (most recent): {runs}. The month's total is in showback, category LLM.",
    agent: "Agent",
    runs: "Runs",
    completed: "Completed",
    calls: "Calls",
    tokensIn: "Input tokens",
    tokensOut: "Output tokens",
    cost: "Cost",
    total: "Total",
    empty: "No agent runs yet.",
  },
  home: {
    heading: "What you can do here",
    analyst: {
      queue: {
        title: "Review queue",
        body: "Cases in manual review, with each held Pix's deadline. The most urgent comes first.",
      },
      decide: {
        title: "Verdict",
        body: "The agent suggests an opinion with evidence; you decide. The verdict is final and recorded with your id.",
      },
    },
    finops: {
      showback: {
        title: "Showback",
        body: "Cost of every cost center in the month, by consumer, use case, factor and price version.",
      },
      budgets: {
        title: "Budgets",
        body: "How much of each budget is used, with alerts at 80% and 100%.",
      },
      llm: {
        title: "LLM cost",
        body: "What the agents spent on the model, by agent and by cost center.",
      },
    },
    open: "Open",
    soon: "Coming soon",
  },
  errors: {
    title: "The dashboard could not load",
    notConfigured: "This dashboard has no operator key. Set AAO_OPERATOR_KEY on the server.",
    unauthorized: "The operator key was refused: it is invalid, revoked or not an operator key.",
    forbidden: "This screen is not for your operator role.",
    unavailable: "The orchestrator API did not answer. Try again in a moment.",
    retry: "Try again",
  },
};
