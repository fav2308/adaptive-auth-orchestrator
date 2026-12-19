/**
 * What the walkthrough says, per language: the captions (what the screen is) and the
 * operator's thoughts (why they look at or click something). Screen labels are not here:
 * the walkthrough takes them from the dashboard's own dictionaries.
 */
export type Script = {
  captions: Record<
    | "home"
    | "search"
    | "case"
    | "verdict"
    | "back"
    | "decisions"
    | "trace"
    | "policies"
    | "finops"
    | "showback"
    | "explorer"
    | "matrix",
    string
  >;
  thoughts: Record<
    | "queue"
    | "nextCase"
    | "search"
    | "customer"
    | "option"
    | "cpf"
    | "deadline"
    | "newDevice"
    | "highValue"
    | "fraud"
    | "review"
    | "confirm"
    | "back"
    | "decisions"
    | "filters"
    | "openDecision"
    | "timeout"
    | "policies"
    | "northStar"
    | "projection"
    | "overBudget"
    | "openShowback"
    | "forecast"
    | "matrix",
    string
  >;
};

export const SCRIPTS: Record<"en-US" | "pt-BR", Script> = {
  "en-US": {
    captions: {
      home: "Fraud analyst: the queue at a glance",
      search: "Search by the customer's CPF (shown masked) or by case id",
      case: "A held Pix: the deadline, the facts and why the score",
      verdict: "The analyst decides; recording always asks to confirm",
      back: "Back: nothing is recorded in this demo",
      decisions: "Every decision, filterable, with its time and cost",
      trace: "The trace: each step with its time and cost event",
      policies: "Policies, read-only: bands after the security floor, and the shadow",
      finops: "FinOps: secured authentications per real, and the month's pace",
      showback: "Showback: each cost is charged to whoever triggered it",
      explorer: "Cost explorer: by day and category, forecast per cost center",
      matrix: "Cost center by category, and each budget with its alerts",
    },
    thoughts: {
      queue: "Two cases waiting. Is any of them close to its deadline?",
      nextCase: "This one has 24 minutes left: I start here.",
      search: "The customer is on the phone: I search by their CPF.",
      customer: "Two decisions for this CPF. Only the masked number shows.",
      option: "That is the held Pix, waiting for me. Open it.",
      cpf: "The case shows the CPF masked too: nobody sees the whole number.",
      deadline: "Without my verdict in 24 minutes, the Pix is denied.",
      newDevice: "First time on this device: +20 points.",
      highValue: "R$1,500 from a new account, on a new device. Suspicious.",
      fraud: "New device plus a high-value Pix: I call it fraud.",
      review: "One last look before it is final.",
      confirm: "Final and audited. In real life I would confirm here...",
      back: "...but this is a demo, so I back out.",
      decisions: "How did the orchestrator decide this one?",
      filters: "I can filter by outcome, consumer, reason code or score.",
      openDecision: "Manual review, flagged as degraded. Let me see why.",
      timeout: "The bureau timed out at 250 ms: the decision went on degraded.",
      policies: "Which policy sent it to review?",
      northStar: "How much security does each real buy us?",
      projection: "At this pace we end the month right on budget.",
      overBudget: "Payments is already over budget. Who spent it?",
      openShowback: "The showback will tell me.",
      forecast: "At this pace, payments breaks its budget on 12/02.",
      matrix: "Cards: most of it is enrichment. Worth a talk with that team.",
    },
  },
  "pt-BR": {
    captions: {
      home: "Analista de fraude: a fila num relance",
      search: "Busca pelo CPF do cliente (mostrado mascarado) ou pelo id do caso",
      case: "Um Pix retido: o prazo, os fatos e o porquê do score",
      verdict: "Quem decide é o analista; registrar sempre pede confirmação",
      back: "Voltar: nada é registrado nesta demonstração",
      decisions: "Todas as decisões, com filtros, tempo e custo",
      trace: "O trace: cada etapa com seu tempo e seu evento de custo",
      policies: "Políticas, só leitura: faixas após o piso de segurança, e a sombra",
      finops: "FinOps: autenticações seguras por real e o ritmo do mês",
      showback: "Showback: cada custo vai para quem o disparou",
      explorer: "Explorador de custos: por dia e categoria, previsão por centro de custo",
      matrix: "Centro de custo por categoria, e cada orçamento com seus alertas",
    },
    thoughts: {
      queue: "Dois casos esperando. Algum perto do prazo?",
      nextCase: "Este tem 24 minutos: começo por ele.",
      search: "O cliente está na linha: busco pelo CPF dele.",
      customer: "Duas decisões neste CPF. Só aparece o número mascarado.",
      option: "É o Pix retido, esperando por mim. Abro.",
      cpf: "O caso também mostra o CPF mascarado: ninguém vê o número inteiro.",
      deadline: "Sem meu veredito em 24 minutos, o Pix é negado.",
      newDevice: "Primeira vez neste aparelho: +20 pontos.",
      highValue: "R$ 1.500 de uma conta nova, num aparelho novo. Suspeito.",
      fraud: "Aparelho novo e Pix alto: para mim é fraude.",
      review: "Uma última olhada antes de ficar definitivo.",
      confirm: "Definitivo e auditado. Na vida real eu confirmaria aqui...",
      back: "...mas é uma demonstração, então eu volto.",
      decisions: "Como o orquestrador decidiu este caso?",
      filters: "Posso filtrar por resultado, consumidor, motivo ou score.",
      openDecision: "Revisão manual, marcada como degradada. Vamos ver por quê.",
      timeout: "O bureau estourou o tempo em 250 ms: a decisão seguiu degradada.",
      policies: "Qual política mandou para revisão?",
      northStar: "Quanta segurança cada real compra?",
      projection: "Neste ritmo fechamos o mês no limite do orçamento.",
      overBudget: "Pagamentos já estourou o orçamento. Quem gastou?",
      openShowback: "O showback vai me dizer.",
      forecast: "Neste ritmo, pagamentos estoura o orçamento em 02/12.",
      matrix: "Cartões: a maior parte é enriquecimento. Vale conversar com o time.",
    },
  },
};
