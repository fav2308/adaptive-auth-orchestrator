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
    soon: "Coming soon",
  },
  errors: {
    title: "The dashboard could not load",
    notConfigured: "This dashboard has no operator key. Set AAO_OPERATOR_KEY on the server.",
    unauthorized: "The operator key was refused: it is invalid, revoked or not an operator key.",
    unavailable: "The orchestrator API did not answer. Try again in a moment.",
    retry: "Try again",
  },
};
