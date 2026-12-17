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
    soon: "Em breve",
  },
  errors: {
    title: "Não foi possível carregar o painel",
    notConfigured: "Este painel não tem uma chave de operador. Defina AAO_OPERATOR_KEY no servidor.",
    unauthorized: "A chave de operador foi recusada: ela é inválida, foi revogada ou não é de operador.",
    forbidden: "Esta tela não é do seu perfil de operador.",
    unavailable: "A API do orquestrador não respondeu. Tente de novo em instantes.",
    retry: "Tentar de novo",
  },
};

export type Messages = typeof ptBR;
