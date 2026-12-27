// Captions and cards of the Orla demo video (make demo-video), one set per language.
// Draft wording by the mobile engineer for the copywriter to review (voice-and-tone.md).
// Everything in the video is SYNTHETIC: the cards say so.

export const CAPTIONS = {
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
    bind: "Celular novo: o orquestrador pede o rosto antes de confiar neste aparelho.",
    home: "Pronto. Lúcia está no app, com o saldo de uma conta aberta há 10 dias.",
    pix1: "Um Pix de R$ 50,00 para uma chave nova.",
    routine: "Conta nova: a política pede a senha. Uma confirmação de rotina.",
    panel:
      "O painel de demonstração liga um cenário SINTÉTICO: uma rede Wi-Fi nova.",
    banner: "A faixa DEMO fica visível enquanto o cenário estiver ligado.",
    pix2: "Agora um Pix de R$ 1.500,00: valor alto pede mais garantia.",
    otp: "O orquestrador escolhe o código por WhatsApp. No demo, o código é 123456.",
    pix3: "Mais R$ 2.000,00: passa de R$ 3.000 em 24 h numa conta nova.",
    held: "O Pix fica em análise: resposta até a hora marcada, valor reservado do saldo.",
    decisions:
      "No painel do operador, as decisões filtradas por Origem = Cenário (demo).",
    badge:
      "Cada evento do cenário leva o selo DEMO e fica fora do aprendizado.",
    trace:
      "O trace mostra os sinais do app: quais seções vieram e quais não. Nunca os valores.",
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
      "Lúcia signs in on this phone for the first time: she picks her account and types her password.",
    bind: "A new phone: the orchestrator asks for a face check before trusting it.",
    home: "Done. Lúcia is in the app, with the balance of a 10-day-old account.",
    pix1: "A R$ 50.00 Pix to a new key.",
    routine:
      "A new account: the policy asks for the password. A routine check.",
    panel: "The demo panel turns on a SYNTHETIC scenario: a new Wi-Fi network.",
    banner: "The DEMO strip stays on screen while the scenario is on.",
    pix2: "Now a R$ 1,500.00 Pix: a high amount needs more assurance.",
    otp: "The orchestrator picks a WhatsApp code. In the demo, the code is 123456.",
    pix3: "Another R$ 2,000.00: over R$ 3,000 in 24 h on a new account.",
    held: "The Pix is held for review: an answer by the time shown, the amount reserved.",
    decisions:
      "In the operator dashboard, the decisions filtered by Origin = Scenario (demo).",
    badge:
      "Every scenario event carries the DEMO badge and stays out of learning.",
    trace:
      "The trace shows the app's signals: which sections came and which did not. Never the values.",
    review:
      "In the review queue, the analyst marks the held Pix as legitimate.",
    released: "Back in the app: the Pix was released after the review.",
  },
};
