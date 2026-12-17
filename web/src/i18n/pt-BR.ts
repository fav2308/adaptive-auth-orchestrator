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
    soon: "Em breve",
  },
  errors: {
    title: "Não foi possível carregar o painel",
    notConfigured: "Este painel não tem uma chave de operador. Defina AAO_OPERATOR_KEY no servidor.",
    unauthorized: "A chave de operador foi recusada: ela é inválida, foi revogada ou não é de operador.",
    unavailable: "A API do orquestrador não respondeu. Tente de novo em instantes.",
    retry: "Tentar de novo",
  },
};

export type Messages = typeof ptBR;
