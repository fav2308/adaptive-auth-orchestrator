/** Brazilian Portuguese: the reference dictionary. Every other locale has the same keys. */
export const ptBR = {
  app: {
    title: "Orquestrador de Autenticação Adaptativa",
    subtitle: "Painel do operador",
    syntheticNotice: "Dados SINTÉTICOS. Nenhum dado pessoal real.",
  },
  language: {
    label: "Idioma",
    switchTo: "Mudar para inglês",
  },
  operator: {
    signedAs: "Operador {operator}",
    role: {
      analyst: "Analista de fraude",
      finops: "FinOps",
    },
  },
  nav: {
    label: "Navegação",
    home: "Início",
    showback: "Showback",
    reviews: "Fila de revisão",
    glossary: "Glossário",
  },
  palette: {
    open: "Buscar",
    openLabel: "Abrir a busca e os comandos (Ctrl ou ⌘ + K)",
    title: "Busca e comandos",
    placeholder: "Caso, consumidor, centro de custo ou comando…",
    groups: {
      navigate: "Ir para",
      actions: "Ações",
      cases: "Casos na fila",
      costCenters: "Centros de custo (mês atual)",
    },
    empty: "Nada encontrado.",
    searching: "Buscando…",
    hint: "↑ ↓ para escolher · Enter para abrir · Esc para fechar",
    openCase: "Abrir o caso {event}",
    caseHit: "Caso {event}",
    score: "score {score}",
    commands: {
      tour: "Abrir o tour guiado desta tela",
      shortcuts: "Ver os atalhos de teclado",
      themeDark: "Usar o tema escuro",
      themeLight: "Usar o tema claro",
      themeSystem: "Usar o tema do sistema",
    },
  },
  shortcuts: {
    title: "Atalhos de teclado",
    button: "Atalhos de teclado",
    close: "Fechar",
    then: "depois",
    or: "ou",
    note: "Um atalho nunca registra um veredito: as teclas 1, 2 e 3 só escolhem a opção; registrar continua no botão.",
    groups: {
      global: "Em qualquer tela",
      queue: "Na fila de revisão",
      case: "Num caso",
      showback: "No showback",
    },
    items: {
      palette: "Abrir a busca e os comandos",
      help: "Mostrar estes atalhos",
      goHome: "Ir para o início",
      goQueue: "Ir para a fila de revisão",
      goShowback: "Ir para o showback",
      goGlossary: "Ir para o glossário",
      tour: "Abrir o tour guiado desta tela",
      rows: "Próximo / caso anterior",
      open: "Abrir o caso escolhido",
      verdict: "Escolher Legítimo, Fraude ou Inconclusivo (não registra)",
      months: "Mês anterior / próximo mês",
    },
  },
  shell: {
    skip: "Pular para o conteúdo",
    environment: "SINTÉTICO",
    environmentHint: "Ambiente de demonstração: todos os dados são sintéticos.",
    operator: "Operador",
    breadcrumb: "Você está em",
    groups: {
      operation: "Operação",
      finops: "FinOps",
      help: "Ajuda",
    },
    theme: {
      label: "Tema",
      dark: "Escuro",
      light: "Claro",
      system: "Do sistema",
    },
  },
  showback: {
    title: "Showback",
    intro:
      "Custo registrado de cada centro de custo no mês. Cada valor foi congelado com a versão de preço vigente no momento do evento; o custo de enriquecimento compartilhado é de quem disparou a consulta.",
    period: {
      label: "Mês",
      previous: "Mês anterior",
      next: "Próximo mês",
      current: "Mês atual",
    },
    exportCsv: "Exportar CSV",
    totals: {
      spent: "Gasto no mês",
      budget: "Orçamento somado",
      centers: "Centros de custo",
    },
    matrix: {
      title: "Por centro de custo e categoria",
      costCenter: "Centro de custo",
      total: "Total",
    },
    category: {
      factor: "Fatores",
      enrichment: "Enriquecimento",
      llm: "LLM",
    },
    useCase: {
      login: "Login",
      pix: "Pix",
      credit_request: "Pedido de crédito",
      profile_change: "Alteração de cadastro",
    },
    budget: {
      title: "Orçamentos",
      consumed: "{pct}% de {budget}",
      noBudget: "Sem orçamento definido",
      remaining: "Restam {amount}",
      exceeded: "Acima do orçamento em {amount}",
      status: {
        none: "Sem orçamento",
        ok: "Dentro do orçamento",
        warning: "Atenção: passou de 80%",
        over: "Orçamento estourado",
      },
      alert: "Alerta de {threshold}% em {at}",
      unregistered: "Sem consumidor ativo",
    },
    lines: {
      summary: "Detalhe por consumidor e item ({count})",
      consumer: "Consumidor",
      useCase: "Caso de uso",
      category: "Categoria",
      item: "Item",
      provider: "Fornecedor",
      priceVersion: "Versão de preço",
      events: "Eventos",
      total: "Total",
      overBudget: "Acima do orçamento",
      empty: "Nenhum custo registrado neste mês.",
    },
    empty: "Nenhum centro de custo neste mês.",
  },
  reviews: {
    title: "Fila de revisão",
    intro:
      "Casos em revisão manual. Pix retidos com prazo em aberto vêm primeiro, o mais urgente no topo; depois, os demais, do mais antigo para o mais novo.",
    empty: "Nenhum caso aguardando veredito.",
    recorded: "Veredito registrado para o evento {event}.",
    recordedLate: "Veredito registrado para o evento {event}, depois do prazo: o Pix retido continua negado.",
    columns: {
      event: "Evento",
      decidedAt: "Decidido em",
      consumer: "Consumidor",
      useCase: "Caso de uso",
      score: "Score",
      reasons: "Motivos",
      deadline: "Prazo",
      opinion: "Parecer do agente",
    },
    deadline: {
      none: "Sem prazo",
      dueIn: "vence {relative}",
      passed: "Vencido {relative}",
    },
    stats: {
      label: "Resumo da fila",
      total: "Na fila",
      due: "Com prazo correndo",
      passed: "Prazo vencido",
      withOpinion: "Com parecer do agente",
    },
    noOpinion: "Sem parecer",
    open: "Abrir caso",
    back: "Voltar para a fila",
  },
  case: {
    title: "Caso {event}",
    passedWarning:
      "O prazo deste Pix venceu: ele já foi negado. Um veredito agora é registrado como atrasado e não libera o Pix.",
    dueWarning: "Pix retido: o veredito precisa chegar até {at} ({relative}). Sem veredito até lá, o Pix é negado.",
    facts: {
      title: "Fatos da decisão",
      outcome: "Resultado",
      score: "Score",
      confidence: "Confiança do score",
      useCase: "Caso de uso",
      channel: "Canal",
      value: "Valor",
      assurance: "Garantia exigida",
      factor: "Fator escolhido",
      policy: "Versão da política",
      scorer: "Versão do score",
      degraded: "Sinais degradados",
      decidedAt: "Decidido em",
      consumer: "Consumidor",
      yes: "Sim",
      no: "Não",
      none: "—",
    },
    reasons: {
      title: "Motivos (reason codes)",
    },
    signals: {
      title: "Sinais no momento da decisão",
      device: "Dispositivo",
      bureau: "Bureau",
      unavailable: "Indisponível",
    },
    explanation: {
      title: "Explicação já gerada",
      none: "Nenhuma explicação foi gerada para esta decisão. Os motivos acima são a fonte de verdade.",
    },
    outcome: {
      allow: "Permitir",
      step_up: "Pedir autenticação",
      deny: "Negar",
      manual_review: "Revisão manual",
    },
    assurance: {
      none: "Nenhuma",
      low: "Baixa",
      substantial: "Substancial",
      high: "Alta",
    },
  },
  opinion: {
    title: "Parecer do agente",
    disclaimer: "É uma sugestão com evidências. Quem decide é você.",
    none: "O agente ainda não deu parecer sobre este caso.",
    request: "Pedir parecer ao agente",
    requesting: "Pedindo parecer…",
    recommendation: "Recomendação",
    confidence: "Confiança",
    rationale: "Justificativa",
    evidence: "Evidências",
    source: {
      decision: "Decisão",
      history: "Histórico",
    },
    level: {
      low: "Baixa",
      medium: "Média",
      high: "Alta",
    },
    errors: {
      disabled: "O agente está desligado neste ambiente (sem LLM). Você pode registrar o veredito sem parecer.",
      unavailable: "O agente não conseguiu concluir o parecer agora. Tente de novo ou decida sem ele.",
      failed: "Não foi possível pedir o parecer. Tente de novo.",
    },
  },
  verdict: {
    title: "Seu veredito",
    suggested: "Sugerido pelo agente",
    legend: "Veredito",
    options: {
      legitimate: "Legítimo",
      fraud: "Fraude",
      inconclusive: "Inconclusivo",
    },
    hints: {
      legitimate: "A operação é do cliente.",
      fraud: "A operação não é do cliente.",
      inconclusive: "Não há elementos para concluir; fica registrado assim.",
    },
    notes: "Observações (opcional)",
    notesHint: "Até 1000 caracteres. Dados pessoais são mascarados antes de gravar.",
    final: "O veredito é final e fica registrado com o seu id de operador ({operator}).",
    submit: "Registrar veredito",
    submitting: "Registrando…",
    agrees: "Igual à recomendação do agente",
    disagrees: "Diferente da recomendação do agente",
    errors: {
      choose: "Escolha um veredito.",
      gone: "Este caso não está mais na fila: outro veredito já foi registrado.",
      conflict: "Esta tentativa já foi usada com outro conteúdo. Recarregue a página e tente de novo.",
      failed: "Não foi possível registrar o veredito. Tente de novo.",
    },
  },
  llm: {
    title: "Custo de LLM por agente",
    note: "Execuções de agentes consideradas (as mais recentes): {runs}. O total do mês está no showback, categoria LLM.",
    agent: "Agente",
    runs: "Execuções",
    completed: "Concluídas",
    calls: "Chamadas",
    tokensIn: "Tokens de entrada",
    tokensOut: "Tokens de saída",
    cost: "Custo",
    total: "Total",
    empty: "Nenhuma execução de agente ainda.",
  },
  home: {
    heading: "O que você pode fazer aqui",
    analyst: {
      queue: {
        title: "Fila de revisão",
        body: "Casos em revisão manual, com o prazo de cada Pix retido. O mais urgente vem primeiro.",
      },
      decide: {
        title: "Veredito",
        body: "O agente sugere um parecer com evidências; quem decide é você. O veredito é final e fica registrado com o seu id.",
      },
    },
    finops: {
      showback: {
        title: "Showback",
        body: "Custo de todos os centros de custo no mês, por consumidor, caso de uso, fator e versão de preço.",
      },
      budgets: {
        title: "Orçamentos",
        body: "Quanto de cada orçamento já foi consumido, com alertas em 80% e 100%.",
      },
      llm: {
        title: "Custo de LLM",
        body: "Quanto os agentes gastaram com o modelo, por agente e por centro de custo.",
      },
    },
    open: "Abrir",
  },
  errors: {
    title: "Não foi possível carregar o painel",
    notConfigured: "Este painel não tem uma chave de operador. Defina AAO_OPERATOR_KEY no servidor.",
    unauthorized: "A chave de operador foi recusada: ela é inválida, foi revogada ou não é de operador.",
    forbidden: "Esta tela não é do seu perfil de operador.",
    unavailable: "A API do orquestrador não respondeu. Tente de novo em instantes.",
    retry: "Tentar de novo",
  },
  tour: {
    start: "Tour guiado",
    startLabel: "Abrir o tour guiado desta tela",
    next: "Próximo",
    prev: "Anterior",
    done: "Concluir",
    close: "Pular o tour",
    progress: "{{current}} de {{total}}",
    steps: {
      welcomeAnalyst: {
        title: "Boas-vindas, analista de fraude",
        body: "Aqui você entende as decisões do orquestrador e revisa os casos que foram para revisão manual. Use as setas do teclado para navegar e Esc para sair; o botão Tour guiado repete este passeio.",
      },
      welcomeFinops: {
        title: "Boas-vindas, FinOps",
        body: "Aqui você vê o custo de autenticação de cada centro de custo, os orçamentos e o custo de LLM. Use as setas do teclado para navegar e Esc para sair; o botão Tour guiado repete este passeio.",
      },
      identity: {
        title: "Quem você é aqui",
        body: "O painel age com uma chave de operador que fica só no servidor, nunca no navegador. Cada painel tem um perfil: o que você registra leva o seu id de operador.",
      },
      language: {
        title: "Idioma",
        body: "Troque entre português e inglês a qualquer momento. A escolha fica salva neste navegador.",
      },
      cardQueue: {
        title: "Fila de revisão",
        body: "Os casos que a política mandou para revisão manual esperam um veredito seu. Pix retidos têm prazo.",
      },
      cardShowback: {
        title: "Showback",
        body: "O custo de cada centro de custo no mês, por consumidor, caso de uso, fator e versão de preço.",
      },
      cardBudgets: {
        title: "Orçamentos",
        body: "Cada centro de custo tem um orçamento mensal, com alertas em 80% e 100%.",
      },
      cardLlm: {
        title: "Custo de LLM",
        body: "Os agentes rodam fora do caminho da decisão, e o que gastam com o modelo também é custo registrado.",
      },
      queue: {
        title: "A ordem da fila",
        body: "Primeiro os Pix retidos com prazo em aberto, o prazo mais próximo no topo; depois os demais casos, do mais antigo para o mais novo.",
      },
      deadline: {
        title: "O prazo do Pix retido",
        body: "Um Pix retido tem 30 minutos de dia (06:00 às 20:00, horário de Brasília) e 60 minutos à noite. Sem veredito até o prazo, o Pix é negado (PIX_REVIEW_EXPIRED): um Pix de valor nunca é liberado por omissão.",
      },
      help: {
        title: "Como funciona",
        body: "Cada tela tem este resumo das regras e um link para o glossário.",
      },
      caseDeadline: {
        title: "Prazo deste caso",
        body: "Enquanto o prazo está aberto, um veredito legítimo libera o Pix. Depois dele, o veredito ainda fica registrado, marcado como atrasado, mas o Pix continua negado.",
      },
      facts: {
        title: "Os fatos da decisão",
        body: "O que o orquestrador decidiu, com o score, a versão da política e a do score. A decisão é determinística e pode ser reavaliada com as mesmas entradas.",
      },
      reasons: {
        title: "Os motivos",
        body: "Cada reason code explica uma parte do score ou da política. São a fonte de verdade; a explicação em texto, quando existe, só os descreve.",
      },
      opinion: {
        title: "O parecer do agente é uma sugestão",
        body: "Se quiser, peça ao agente de revisão um parecer com evidências da decisão e do histórico. Ele só roda quando você pede, e o custo vai para o centro de custo interno risk-platform. Quem decide é você.",
      },
      verdict: {
        title: "O veredito é seu e é final",
        body: "Escolha legítimo, fraude ou inconclusivo. Nada vem marcado, nem a recomendação do agente. O veredito fica registrado com o seu id de operador e não pode ser alterado; as observações têm os dados pessoais mascarados antes de gravar.",
      },
      period: {
        title: "O mês",
        body: "O mês é o do calendário no horário de Brasília. Navegue entre os meses aqui.",
      },
      totals: {
        title: "Totais",
        body: "O gasto do mês somado de todos os centros de custo, inclusive o gasto de centros sem consumidor ativo.",
      },
      matrix: {
        title: "Quem paga cada custo",
        body: "Cada tentativa de fator e cada consulta de enriquecimento geram um evento de custo do consumidor que disparou a chamada. Um enriquecimento compartilhado é de quem disparou a consulta; o reuso por outros é gratuito.",
      },
      budgets: {
        title: "Orçamentos e alertas",
        body: "Alertas em 80% e 100% do orçamento mensal. Passar do orçamento fica registrado e sinalizado, mas nunca muda uma decisão.",
      },
      lines: {
        title: "Preço congelado",
        body: "Cada custo é congelado no momento do evento com a sua price_version. Os eventos de custo são só de inclusão: nada é alterado depois.",
      },
      export: {
        title: "Exportar CSV",
        body: "Baixe o relatório do mês em CSV para conciliar com as faturas dos provedores.",
      },
      llm: {
        title: "Custo de LLM",
        body: "O custo de LLM vai para o consumidor que pediu; execuções agendadas e pareceres de revisão vão para o risk-platform (CC-9100). Ele conta no orçamento e nos alertas, mas nunca bloqueia.",
      },
    },
  },
  help: {
    title: "Como funciona",
    glossaryLink: "Ver o glossário",
    screens: {
      home: [
        "Cada painel atende a um perfil: analista de fraude ou FinOps.",
        "A chave de operador fica só no servidor; o navegador nunca a recebe.",
        "Nenhum LLM participa da decisão: score determinístico mais política versionada.",
      ],
      reviews: [
        "A fila lista as decisões em revisão manual que ainda não têm veredito.",
        "Pix retidos vêm primeiro, pelo prazo mais próximo; depois os demais, do mais antigo.",
        "Prazo do Pix retido: 30 minutos de dia (06:00 às 20:00, Brasília) e 60 minutos à noite. Sem veredito, o Pix é negado.",
      ],
      case: [
        "Ler um caso nunca chama o LLM. O parecer do agente só roda quando você pede.",
        "O parecer é uma sugestão com evidências; quem decide é você.",
        "O veredito é final, fica com o seu id de operador e não pode ser alterado.",
        "Um veredito depois do prazo fica registrado como atrasado e não libera o Pix.",
      ],
      showback: [
        "Todo custo é um evento só de inclusão, congelado no momento do evento com a price_version.",
        "O custo vai para o consumidor que disparou a chamada; o enriquecimento compartilhado é de quem disparou a consulta.",
        "O orçamento de um centro de custo é a soma dos orçamentos dos seus consumidores ativos.",
        "Alertas em 80% e 100%. Passar do orçamento nunca muda uma decisão.",
      ],
    },
  },
  glossary: {
    title: "Glossário",
    intro: "Os termos do painel, como o produto os define.",
    terms: {
      score: {
        term: "Score de risco",
        definition: "Nota de risco determinística e reproduzível de um evento, com os reason codes que a explicam.",
      },
      reasonCode: {
        term: "Reason code",
        definition: "Código que explica uma parte do score ou da política aplicada. É a fonte de verdade de uma decisão.",
      },
      policy: {
        term: "Política versionada",
        definition: "Regras que transformam o score em resultado: permitir, pedir um fator (step-up), negar ou mandar para revisão manual. Toda decisão guarda a versão usada.",
      },
      assurance: {
        term: "Nível de garantia",
        definition: "Quanta certeza de identidade a política exige. O orquestrador escolhe o fator mais barato e de menor atrito que atinge esse nível.",
      },
      floor: {
        term: "Piso de segurança",
        definition: "Exigência mínima de cada caso de uso, que nenhuma política de consumidor pode baixar.",
      },
      degraded: {
        term: "Sinal degradado",
        definition: "Um provedor não respondeu a tempo. Isso reduz a confiança, não a disponibilidade; cada caso de uso tem a sua regra à prova de falha.",
      },
      manualReview: {
        term: "Revisão manual",
        definition: "Resultado em que uma pessoa decide. O caso entra na fila de revisão até receber um veredito.",
      },
      heldPix: {
        term: "Pix retido e prazo",
        definition: "Pix enviado para revisão manual. Tem 30 minutos de dia e 60 à noite (Brasília); sem veredito até lá, é negado com PIX_REVIEW_EXPIRED.",
      },
      opinion: {
        term: "Parecer do agente",
        definition: "Sugestão do agente de revisão (fraude, legítimo ou inconclusivo) com confiança e evidências. Não decide nada.",
      },
      verdict: {
        term: "Veredito",
        definition: "A decisão do analista: legítimo, fraude ou inconclusivo. É final, fica com o id do operador e vira rótulo para as análises.",
      },
      consumer: {
        term: "Consumidor",
        definition: "O produto que chama o orquestrador (cartões, Pix, cadastro), com o seu centro de custo, unidade de negócio e caso de uso. Consumidor não cadastrado é recusado.",
      },
      costCenter: {
        term: "Centro de custo",
        definition: "Para onde vai o custo de um consumidor. O orçamento mensal é por centro de custo.",
      },
      costEvent: {
        term: "Evento de custo",
        definition: "Registro só de inclusão de cada tentativa de fator e de cada consulta de enriquecimento, com o preço congelado no momento.",
      },
      priceVersion: {
        term: "price_version",
        definition: "A versão da tabela de preços usada para congelar o custo de um evento.",
      },
      attribution: {
        term: "Atribuição a quem disparou",
        definition: "O custo de um enriquecimento compartilhado vai para o consumidor que disparou a consulta; o reuso por outros é gratuito.",
      },
      showback: {
        term: "Showback",
        definition: "Relatório do custo por centro de custo, caso de uso, fator e período, exportável em CSV.",
      },
      budget: {
        term: "Orçamento e alertas",
        definition: "Orçamento mensal por centro de custo, com alertas em 80% e 100%. Passar dele é registrado, mas nunca muda uma decisão.",
      },
      unregistered: {
        term: "Gasto sem cadastro",
        definition: "Gasto de um centro de custo que não tem mais consumidor ativo. Aparece no showback para nada ficar de fora.",
      },
      llmCost: {
        term: "Custo de LLM",
        definition: "O que os agentes gastam com o modelo. Vai para o consumidor que pediu; execuções agendadas e pareceres vão para o risk-platform (CC-9100).",
      },
      idempotency: {
        term: "Chave de idempotência",
        definition: "Identificador de uma tentativa de escrita. Repetir a mesma tentativa não grava duas vezes.",
      },
      operatorKey: {
        term: "Chave de operador",
        definition: "Credencial do painel com um perfil (analista ou FinOps). Fica no servidor e identifica quem registrou cada veredito.",
      },
    },
  },
};

export type Messages = typeof ptBR;
