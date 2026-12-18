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
    reviews: "Review queue",
    glossary: "Glossary",
  },
  palette: {
    open: "Search",
    openLabel: "Open search and commands (Ctrl or ⌘ + K)",
    title: "Search and commands",
    placeholder: "Case, consumer, cost center or command…",
    groups: {
      navigate: "Go to",
      actions: "Actions",
      cases: "Cases in the queue",
      costCenters: "Cost centers (this month)",
    },
    empty: "Nothing found.",
    searching: "Searching…",
    hint: "↑ ↓ to choose · Enter to open · Esc to close",
    openCase: "Open case {event}",
    caseHit: "Case {event}",
    score: "score {score}",
    commands: {
      tour: "Open this screen's guided tour",
      shortcuts: "See the keyboard shortcuts",
      themeDark: "Use the dark theme",
      themeLight: "Use the light theme",
      themeSystem: "Use the system theme",
    },
  },
  shortcuts: {
    title: "Keyboard shortcuts",
    button: "Keyboard shortcuts",
    close: "Close",
    then: "then",
    or: "or",
    note: "A shortcut never records a verdict: keys 1, 2 and 3 only choose the option; recording is still the button.",
    groups: {
      global: "On any screen",
      queue: "In the review queue",
      case: "In a case",
      showback: "In the showback",
    },
    items: {
      palette: "Open search and commands",
      help: "Show these shortcuts",
      goHome: "Go to home",
      goQueue: "Go to the review queue",
      goShowback: "Go to the showback",
      goGlossary: "Go to the glossary",
      tour: "Open this screen's guided tour",
      rows: "Next / previous case",
      open: "Open the chosen case",
      verdict: "Choose Legitimate, Fraud or Inconclusive (does not record)",
      months: "Previous / next month",
    },
  },
  shell: {
    skip: "Skip to content",
    environment: "SYNTHETIC",
    environmentHint: "Demo environment: all data is synthetic.",
    operator: "Operator",
    breadcrumb: "You are here",
    groups: {
      operation: "Operations",
      finops: "FinOps",
      help: "Help",
    },
    theme: {
      label: "Theme",
      dark: "Dark",
      light: "Light",
      system: "System",
    },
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
  reviews: {
    title: "Review queue",
    intro:
      "Cases in manual review. Held Pix with an open deadline come first, most urgent on top; then the rest, oldest first.",
    empty: "No case is waiting for a verdict.",
    recorded: "Verdict recorded for event {event}.",
    recordedLate: "Verdict recorded for event {event}, after the deadline: the held Pix stays denied.",
    columns: {
      event: "Event",
      decidedAt: "Decided at",
      consumer: "Consumer",
      useCase: "Use case",
      score: "Score",
      reasons: "Reasons",
      deadline: "Deadline",
      opinion: "Agent opinion",
    },
    deadline: {
      none: "No deadline",
      dueIn: "due {relative}",
      passed: "Passed {relative}",
    },
    stats: {
      label: "Queue summary",
      total: "In the queue",
      due: "Deadline running",
      passed: "Deadline passed",
      withOpinion: "With agent opinion",
    },
    noOpinion: "No opinion",
    open: "Open case",
    back: "Back to the queue",
  },
  case: {
    title: "Case {event}",
    passedWarning:
      "This Pix's deadline has passed: it was already denied. A verdict now is recorded as late and does not release the Pix.",
    dueWarning: "Held Pix: the verdict must arrive by {at} ({relative}). Without a verdict by then, the Pix is denied.",
    facts: {
      title: "Decision facts",
      outcome: "Outcome",
      score: "Score",
      confidence: "Score confidence",
      useCase: "Use case",
      channel: "Channel",
      value: "Amount",
      assurance: "Required assurance",
      factor: "Selected factor",
      policy: "Policy version",
      scorer: "Scorer version",
      degraded: "Degraded signals",
      decidedAt: "Decided at",
      consumer: "Consumer",
      yes: "Yes",
      no: "No",
      none: "—",
    },
    reasons: {
      title: "Reasons (reason codes)",
    },
    signals: {
      title: "Signals at decision time",
      device: "Device",
      bureau: "Bureau",
      unavailable: "Unavailable",
    },
    explanation: {
      title: "Explanation already generated",
      none: "No explanation was generated for this decision. The reasons above are the source of truth.",
    },
    outcome: {
      allow: "Allow",
      step_up: "Step up",
      deny: "Deny",
      manual_review: "Manual review",
    },
    assurance: {
      none: "None",
      low: "Low",
      substantial: "Substantial",
      high: "High",
    },
  },
  opinion: {
    title: "Agent opinion",
    disclaimer: "It is a suggestion with evidence. You decide.",
    none: "The agent has not given an opinion on this case yet.",
    request: "Ask the agent for an opinion",
    requesting: "Asking for an opinion…",
    recommendation: "Recommendation",
    confidence: "Confidence",
    rationale: "Rationale",
    evidence: "Evidence",
    source: {
      decision: "Decision",
      history: "History",
    },
    level: {
      low: "Low",
      medium: "Medium",
      high: "High",
    },
    errors: {
      disabled: "The agent is off in this environment (no LLM). You can record the verdict without an opinion.",
      unavailable: "The agent could not complete the opinion now. Try again or decide without it.",
      failed: "The opinion could not be requested. Try again.",
    },
  },
  verdict: {
    title: "Your verdict",
    suggested: "Agent's suggestion",
    legend: "Verdict",
    options: {
      legitimate: "Legitimate",
      fraud: "Fraud",
      inconclusive: "Inconclusive",
    },
    hints: {
      legitimate: "The operation is the customer's.",
      fraud: "The operation is not the customer's.",
      inconclusive: "There is not enough to conclude; it is recorded as such.",
    },
    notes: "Notes (optional)",
    notesHint: "Up to 1000 characters. Personal data is masked before it is stored.",
    final: "The verdict is final and recorded with your operator id ({operator}).",
    submit: "Record verdict",
    submitting: "Recording…",
    agrees: "Same as the agent's recommendation",
    disagrees: "Different from the agent's recommendation",
    errors: {
      choose: "Choose a verdict.",
      gone: "This case is no longer in the queue: a verdict was already recorded.",
      conflict: "This attempt was already used with other content. Reload the page and try again.",
      failed: "The verdict could not be recorded. Try again.",
    },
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
  },
  errors: {
    title: "The dashboard could not load",
    notConfigured: "This dashboard has no operator key. Set AAO_OPERATOR_KEY on the server.",
    unauthorized: "The operator key was refused: it is invalid, revoked or not an operator key.",
    forbidden: "This screen is not for your operator role.",
    unavailable: "The orchestrator API did not answer. Try again in a moment.",
    retry: "Try again",
  },
  tour: {
    start: "Guided tour",
    startLabel: "Open the guided tour of this screen",
    next: "Next",
    prev: "Previous",
    done: "Done",
    close: "Skip the tour",
    progress: "{{current}} of {{total}}",
    steps: {
      welcomeAnalyst: {
        title: "Welcome, fraud analyst",
        body: "Here you understand the orchestrator's decisions and review the cases sent to manual review. Use the arrow keys to move and Esc to leave; the Guided tour button replays this tour.",
      },
      welcomeFinops: {
        title: "Welcome, FinOps",
        body: "Here you see the authentication cost of every cost center, the budgets and the LLM cost. Use the arrow keys to move and Esc to leave; the Guided tour button replays this tour.",
      },
      identity: {
        title: "Who you are here",
        body: "The dashboard acts with an operator key that stays on the server, never in the browser. Each dashboard has one role: what you record carries your operator id.",
      },
      language: {
        title: "Language",
        body: "Switch between Portuguese and English at any time. The choice is saved in this browser.",
      },
      cardQueue: {
        title: "Review queue",
        body: "The cases the policy sent to manual review wait for your verdict. Held Pix have a deadline.",
      },
      cardShowback: {
        title: "Showback",
        body: "Each cost center's cost in the month, by consumer, use case, factor and price version.",
      },
      cardBudgets: {
        title: "Budgets",
        body: "Each cost center has a monthly budget, with alerts at 80% and 100%.",
      },
      cardLlm: {
        title: "LLM cost",
        body: "Agents run outside the decision path, and what they spend on the model is recorded cost too.",
      },
      queue: {
        title: "The queue's order",
        body: "Held Pix with an open deadline come first, nearest deadline on top; then the other cases, oldest first.",
      },
      deadline: {
        title: "A held Pix's deadline",
        body: "A held Pix has 30 minutes by day (06:00 to 20:00, Brasília time) and 60 minutes at night. With no verdict by the deadline, the Pix is denied (PIX_REVIEW_EXPIRED): a Pix of value is never released by default.",
      },
      help: {
        title: "How it works",
        body: "Each screen has this summary of the rules and a link to the glossary.",
      },
      caseDeadline: {
        title: "This case's deadline",
        body: "While the deadline is open, a legitimate verdict releases the Pix. After it, the verdict is still recorded, marked late, but the Pix stays denied.",
      },
      facts: {
        title: "The decision's facts",
        body: "What the orchestrator decided, with the score, the policy version and the scorer version. The decision is deterministic and can be re-evaluated with the same inputs.",
      },
      reasons: {
        title: "The reasons",
        body: "Each reason code explains part of the score or the policy. They are the source of truth; the text explanation, when there is one, only describes them.",
      },
      opinion: {
        title: "The agent's opinion is a suggestion",
        body: "If you want, ask the review agent for an opinion with evidence from the decision and the history. It runs only when you ask, and its cost goes to the internal risk-platform cost center. You decide.",
      },
      verdict: {
        title: "The verdict is yours and final",
        body: "Choose legitimate, fraud or inconclusive. Nothing is preselected, not even the agent's recommendation. The verdict is recorded with your operator id and cannot be changed; personal data in the notes is masked before it is stored.",
      },
      period: {
        title: "The month",
        body: "The month is the calendar month in Brasília time. Move between months here.",
      },
      totals: {
        title: "Totals",
        body: "The month's spend added up over every cost center, including spend of cost centers with no active consumer.",
      },
      matrix: {
        title: "Who pays each cost",
        body: "Each factor attempt and each enrichment query creates a cost event of the consumer that triggered the call. Shared enrichment belongs to whoever triggered the query; reuse by others is free.",
      },
      budgets: {
        title: "Budgets and alerts",
        body: "Alerts at 80% and 100% of the monthly budget. Going over the budget is recorded and flagged, but never changes a decision.",
      },
      lines: {
        title: "Frozen price",
        body: "Each cost is frozen when the event happens, with its price_version. Cost events are append-only: nothing is changed afterwards.",
      },
      export: {
        title: "Export CSV",
        body: "Download the month's report as CSV to reconcile with the providers' invoices.",
      },
      llm: {
        title: "LLM cost",
        body: "LLM cost goes to the consumer that asked; scheduled runs and review opinions go to risk-platform (CC-9100). It counts toward the budget and its alerts, but never blocks.",
      },
    },
  },
  help: {
    title: "How it works",
    glossaryLink: "See the glossary",
    screens: {
      home: [
        "Each dashboard serves one role: fraud analyst or FinOps.",
        "The operator key stays on the server; the browser never receives it.",
        "No LLM takes part in the decision: a deterministic score plus a versioned policy.",
      ],
      reviews: [
        "The queue lists the decisions in manual review that have no verdict yet.",
        "Held Pix come first, nearest deadline first; then the others, oldest first.",
        "A held Pix's deadline: 30 minutes by day (06:00 to 20:00, Brasília) and 60 minutes at night. With no verdict, the Pix is denied.",
      ],
      case: [
        "Reading a case never calls the LLM. The agent's opinion runs only when you ask.",
        "The opinion is a suggestion with evidence; you decide.",
        "The verdict is final, carries your operator id and cannot be changed.",
        "A verdict after the deadline is recorded as late and does not release the Pix.",
      ],
      showback: [
        "Every cost is an append-only event, frozen when the event happens with its price_version.",
        "Cost goes to the consumer that triggered the call; shared enrichment belongs to whoever triggered the query.",
        "A cost center's budget is the sum of the budgets of its active consumers.",
        "Alerts at 80% and 100%. Going over the budget never changes a decision.",
      ],
    },
  },
  glossary: {
    title: "Glossary",
    intro: "The dashboard's terms, as the product defines them.",
    terms: {
      score: {
        term: "Risk score",
        definition: "A deterministic, reproducible risk score of an event, with the reason codes that explain it.",
      },
      reasonCode: {
        term: "Reason code",
        definition: "A code that explains part of the score or of the policy applied. It is the source of truth of a decision.",
      },
      policy: {
        term: "Versioned policy",
        definition: "Rules that turn the score into an outcome: allow, ask for a factor (step-up), deny or send to manual review. Every decision keeps the version used.",
      },
      assurance: {
        term: "Assurance level",
        definition: "How much identity certainty the policy requires. The orchestrator picks the cheapest, least-friction factor that reaches it.",
      },
      floor: {
        term: "Security floor",
        definition: "The minimum requirement of each use case, which no consumer policy can lower.",
      },
      degraded: {
        term: "Degraded signal",
        definition: "A provider did not answer in time. It lowers confidence, not availability; each use case has its own fail-safe rule.",
      },
      manualReview: {
        term: "Manual review",
        definition: "An outcome where a person decides. The case enters the review queue until it gets a verdict.",
      },
      heldPix: {
        term: "Held Pix and deadline",
        definition: "A Pix sent to manual review. It has 30 minutes by day and 60 at night (Brasília); with no verdict by then, it is denied with PIX_REVIEW_EXPIRED.",
      },
      opinion: {
        term: "Agent opinion",
        definition: "A suggestion of the review agent (fraud, legitimate or inconclusive) with confidence and evidence. It decides nothing.",
      },
      verdict: {
        term: "Verdict",
        definition: "The analyst's decision: legitimate, fraud or inconclusive. It is final, carries the operator id and becomes a label for analysis.",
      },
      consumer: {
        term: "Consumer",
        definition: "The product that calls the orchestrator (cards, Pix, onboarding), with its cost center, business unit and use case. An unregistered consumer is rejected.",
      },
      costCenter: {
        term: "Cost center",
        definition: "Where a consumer's cost goes. The monthly budget is per cost center.",
      },
      costEvent: {
        term: "Cost event",
        definition: "An append-only record of each factor attempt and each enrichment query, with the price frozen at that moment.",
      },
      priceVersion: {
        term: "price_version",
        definition: "The version of the price table used to freeze an event's cost.",
      },
      attribution: {
        term: "Attribution to the trigger",
        definition: "The cost of shared enrichment goes to the consumer that triggered the query; reuse by others is free.",
      },
      showback: {
        term: "Showback",
        definition: "The report of cost by cost center, use case, factor and period, exportable as CSV.",
      },
      budget: {
        term: "Budget and alerts",
        definition: "A monthly budget per cost center, with alerts at 80% and 100%. Going over it is recorded, but never changes a decision.",
      },
      unregistered: {
        term: "Unregistered spend",
        definition: "Spend of a cost center that no longer has an active consumer. It shows in the showback so nothing is left out.",
      },
      llmCost: {
        term: "LLM cost",
        definition: "What the agents spend on the model. It goes to the consumer that asked; scheduled runs and opinions go to risk-platform (CC-9100).",
      },
      idempotency: {
        term: "Idempotency key",
        definition: "The identifier of one write attempt. Repeating the same attempt does not write twice.",
      },
      operatorKey: {
        term: "Operator key",
        definition: "The dashboard's credential, with a role (analyst or FinOps). It stays on the server and identifies who recorded each verdict.",
      },
    },
  },
};
