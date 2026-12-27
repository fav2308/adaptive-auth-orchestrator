// Captions and cards of the Orla demo videos (make demo-video), one set per variant and
// language. Two variants: `new_wifi` (orla-demo[.pt-BR].mp4) and `sim_swap`
// (orla-demo-simswap[.pt-BR].mp4). They share the title and end cards, the login, the first
// Pix, the held Pix and the review; each variant adds the captions of its own scenario.
// Draft wording by the mobile engineer for the copywriter to review (voice-and-tone.md).
// Captions state only what the screen and the decision's trace show. Everything in the
// videos is SYNTHETIC: the cards say so.

/** Shared by both variants. */
const COMMON = {
  "pt-BR": {
    labels: { app: "App Orla (simulado)", dashboard: "Painel do operador" },
    title: {
      brand: "Orla",
      line: "Protege sem complicar.",
      product: "Orquestrador de Autenticação Adaptativa",
      note: "Um banco fictício · dados 100% sintéticos",
    },
    end: {
      product: "Orquestrador de Autenticação Adaptativa",
      line: "Score determinístico + política versionada. O fator mais leve que cumpre o nível exigido.",
      note: "App Orla e painel do operador · tudo SIMULADO, nenhum dado real",
    },
    login:
      "Lúcia entra pela primeira vez neste celular: escolhe a conta e digita a senha.",
    bind: "Celular novo: o orquestrador pede uma confirmação pelo rosto antes de confiar nele.",
    home: "Pronto. Lúcia está no app, com o saldo de uma conta aberta há 10 dias.",
    pix1: "Um Pix de R$ 50,00 para uma chave nova.",
    routine: "A política pede a senha de 4 dígitos: uma confirmação de rotina para este Pix.",
    banner: "A faixa DEMO fica visível enquanto o cenário estiver ligado.",
    pix2: "Agora um Pix de R$ 1.500,00: valor mais alto pede uma confirmação a mais.",
    pix3: "Mais R$ 2.000,00: o total passa de R$ 3.000 em 24 h numa conta nova.",
    held: "O Pix fica em análise, com hora para a resposta e o valor reservado do saldo.",
    decisions:
      "No painel do operador, as decisões filtradas por Origem = Cenário (demo).",
    badge:
      "Cada evento do cenário leva o selo DEMO e fica fora do aprendizado.",
    review: "Na fila de revisão, o analista marca o Pix retido como legítimo.",
    released: "De volta ao app: o Pix foi liberado depois da análise.",
  },
  "en-US": {
    labels: { app: "Orla app (simulated)", dashboard: "Operator dashboard" },
    title: {
      brand: "Orla",
      line: "Protection without the hassle.",
      product: "Adaptive Auth Orchestrator",
      note: "A fictitious bank · 100% synthetic data",
    },
    end: {
      product: "Adaptive Auth Orchestrator",
      line: "Deterministic score + versioned policy. The lightest factor that meets the required level.",
      note: "Orla app and operator dashboard · all SIMULATED, no real data",
    },
    login:
      "First sign-in on this phone: Lúcia picks her account and enters her password.",
    bind: "A new phone: the orchestrator asks for a face check before trusting it.",
    home: "Done. Lúcia is in the app, with the balance of a 10-day-old account.",
    pix1: "A R$50.00 Pix to a new key.",
    routine:
      "The policy asks for the 4-digit password: a routine confirmation for this Pix.",
    banner: "The DEMO strip stays on screen while the scenario is on.",
    pix2: "Now a R$1,500.00 Pix: a higher amount needs one extra confirmation.",
    pix3: "Another R$2,000.00: the total tops R$3,000 in 24 hours on a new account.",
    held: "The Pix goes under review, with an answer-by time and the amount set aside.",
    decisions:
      "In the operator dashboard, the decisions filtered by Origin = Scenario (demo).",
    badge:
      "Every scenario event carries the DEMO badge and is kept out of learning.",
    review:
      "In the review queue, the analyst marks the held Pix as legitimate.",
    released: "Back in the app: the Pix was released after review.",
  },
};

export const CAPTIONS = {
  new_wifi: {
    "pt-BR": {
      ...COMMON["pt-BR"],
      panel:
        "O painel de demonstração liga um cenário SINTÉTICO: uma rede Wi-Fi nova.",
      otp: "Pelo valor, não pela rede: o orquestrador pede um código por WhatsApp. No demo, é 123456.",
      trace:
        "No trace, as seções enviadas pelo app: só se cada uma veio, nunca os valores.",
    },
    "en-US": {
      ...COMMON["en-US"],
      panel:
        "The demo panel turns on a SYNTHETIC scenario: a new Wi-Fi network.",
      otp: "The amount, not the new network, calls for a WhatsApp code. In the demo, it’s 123456.",
      trace:
        "In the trace, the sections sent by the app: only whether each one came, never the values.",
    },
  },
  sim_swap: {
    "pt-BR": {
      ...COMMON["pt-BR"],
      panel:
        "O painel de demonstração liga um cenário SINTÉTICO: troca de chip há 1 dia.",
      face: "Desta vez, o orquestrador pede o rosto. O app explica: mudança recente na linha.",
      sim: "No trace, Troca de SIM: há 1 dia, dentro da janela de 7 dias. SMS e WhatsApp ficam de fora.",
      factor:
        "Fator escolhido: face_biometrics, com o reason code SIM_CHANGED_RECENTLY.",
    },
    "en-US": {
      ...COMMON["en-US"],
      panel:
        "The demo panel turns on a SYNTHETIC scenario: a SIM swap 1 day ago.",
      face: "This time it’s a face check. The app says why: a recent change to the phone line.",
      sim: "In the trace, SIM swap: 1 day ago, inside the 7-day window. SMS and WhatsApp codes are out.",
      factor:
        "Chosen factor: face_biometrics, with the reason code SIM_CHANGED_RECENTLY.",
    },
  },
};
