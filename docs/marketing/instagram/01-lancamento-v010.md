# Instagram 01: carrossel de lançamento da v0.1.0

- **Peça 2 do [calendário](../calendar.md)**, quarta 30/12/2026, 12:00 (BRT).
- **Formato:** carrossel de 8 slides, 1080 × 1350 px (4:5).
- **Status:** rascunho. O PM revisa e publica; nenhum agente publica.
- **Objetivo:** mostrar que existe um produto real, aberto e funcionando, construído por um
  PM com agentes de IA, e levar quem se interessar ao repositório (link na bio).

## Identidade visual
- Fundo escuro `#0b1220` nos slides de texto; capturas do painel no **tema claro**, como nos
  GIFs.
- Azul `#338ced` para destaque (a mesma cor de ação do painel). Vermelho só para "fraude".
- Fonte Inter (a mesma do painel). No máximo 25 palavras por slide.
- Selo fixo no canto inferior de todos os slides com captura: **"DADOS SINTÉTICOS"**.
- Número do slide no canto superior direito (1/8, 2/8...).

## Slides

### 1/8: capa
- **Título:** Eu sou PM. Não escrevi o código. E o produto está no ar.
- **Visual:** captura da fila do analista (tema claro) inclinada, ocupando a metade de baixo;
  título em cima, em branco sobre o fundo escuro.
- **Texto curto:** v0.1.0 de um orquestrador antifraude para login, Pix e crédito.
- **Alt text:** Capa com o título "Eu sou PM. Não escrevi o código. E o produto está no ar."
  Abaixo, a tela de uma fila de casos de fraude de um painel web, com o selo "dados
  sintéticos".

### 2/8: o problema
- **Título:** Todo mundo recebe o mesmo SMS.
- **Visual:** dois cartões lado a lado. Esquerda: "Sempre OTP: caro e chato". Direita: "Sem
  fricção: a fraude passa". Um X sobre os dois.
- **Texto curto:** Bancos pedem a mesma autenticação para todos. Ou queimam dinheiro e
  conversão, ou abrem a porta para a fraude.
- **Alt text:** Dois cartões. Um diz "Sempre OTP: caro e chato", o outro diz "Sem fricção: a
  fraude passa". Os dois estão riscados com um X.

### 3/8: a solução
- **Título:** Fricção só quando o risco pede.
- **Visual:** fluxo em 5 caixas da esquerda para a direita: evento (login, Pix, crédito) →
  sinais (aparelho, bureau, comportamento) → score de risco → política versionada → fator
  mais barato que dá conta.
- **Texto curto:** Para cada evento, o orquestrador mede o risco e escolhe o fator mais
  barato que garante a segurança exigida.
- **Alt text:** Diagrama de fluxo com cinco caixas: evento, sinais, score de risco, política
  versionada e fator de autenticação mais barato.

### 4/8: nenhuma IA na decisão
- **Título:** A IA não decide se o seu Pix passa.
- **Visual:** duas faixas horizontais. Em cima, "Caminho da decisão: score + política,
  determinístico, menos de 300 ms". Embaixo, separada por uma linha tracejada, "Fora do
  caminho: agentes de IA explicam decisões e dão parecer em casos".
- **Texto curto:** A decisão é determinística e auditável. Os agentes de IA trabalham ao
  lado: explicam e sugerem. Quem decide um caso é o analista.
- **Alt text:** Duas faixas. A de cima diz que a decisão usa score e política
  determinísticos em menos de 300 milissegundos. A de baixo, separada por uma linha
  tracejada, diz que os agentes de IA explicam decisões e dão parecer fora desse caminho.

### 5/8: o painel do analista
- **Título:** O que o analista de fraude vê.
- **Visual:** captura do caso de um Pix retido (tema claro, pt-BR): prazo em contagem,
  "por que o score é N" com os pontos de cada regra, e o CPF SINTÉTICO mascarado
  (`***.055.433-**`).
- **Texto curto:** Prazo do Pix retido, os pontos de cada regra e o histórico do cliente. O
  CPF aparece sempre mascarado.
- **Alt text:** Tela de um caso de Pix retido de R$ 1.500. Mostra o tempo restante para
  decidir, os pontos de risco de cada regra, como "aparelho novo: +20", e um CPF fictício
  mascarado. Selo "dados sintéticos".

### 6/8: cada centavo tem dono
- **Título:** Quem pagou esse SMS?
- **Visual:** captura da tela de showback (tema claro): a matriz centro de custo × categoria
  e as barras de orçamento com os alertas de 80% e 100%.
- **Texto curto:** Cada custo vai para o centro de custo que disparou. Orçamento, alerta e
  previsão do mês, para o time de FinOps.
- **Alt text:** Tela de custos com uma tabela de centros de custo por categoria e barras de
  orçamento, uma delas acima do limite. Todos os valores são fictícios.

### 7/8: como foi construído
- **Título:** Um PM. Agentes de IA. Zero time emprestado.
- **Visual:** três números grandes em coluna, cada um com a fonte em letra pequena:
  "5 fases (0 a 4)", "96 PRs pequenos", "51 decisões de arquitetura registradas (ADRs)".
  Rodapé: "Feito com Claude Code".
- **Texto curto:** Eu escrevi o PRD, respondi as perguntas de negócio e aprovei cada PR. Os
  agentes escreveram o código e os testes.
- **Alt text:** Três números: 5 fases, 96 pull requests e 51 decisões de arquitetura
  registradas. Rodapé: feito com Claude Code.

### 8/8: chamada
- **Título:** O código é aberto. Vem ver.
- **Visual:** captura da página do repositório no GitHub (sem nenhum dado pessoal visível
  além do nome do repositório) e uma seta apontando para "link na bio".
- **Texto curto:** Tudo com dados sintéticos. Próximo passo: um app de banco simulado que
  alimenta o orquestrador.
- **Alt text:** Página de um repositório de código aberto no GitHub, com uma seta e o texto
  "link na bio".

## Legenda
```
Eu sou PM e acabei de publicar a v0.1.0 de um produto que eu não programei.

É um orquestrador de autenticação e antifraude para login, Pix e crédito:
→ mede o risco de cada evento e só pede fricção quando precisa;
→ escolhe o fator de autenticação mais barato que garante a segurança exigida;
→ atribui cada centavo de custo ao time que o disparou;
→ tem um painel para analistas de fraude e para FinOps.

Uma escolha que eu fiz logo no começo: nenhuma IA generativa decide se uma transação passa.
A decisão é determinística e auditável. Os agentes de IA explicam e sugerem, fora desse
caminho.

Como construí: eu escrevi o PRD, respondi as perguntas de negócio e aprovei cada um dos 96
PRs. Agentes de IA (Claude Code) escreveram o código e os testes.

Todos os dados são SINTÉTICOS: nenhum cliente, nenhum banco, nenhum CPF real.

O repositório é aberto: link na bio.

Qual parte você quer ver por dentro no próximo post?
```

## Hashtags (8)
```
#ProductManagement #InteligenciaArtificial #PrevencaoAFraude #Pix #Fintech #ClaudeCode #AIProductManager #FinOps
```

## Texto do link na bio
`github.com/fav2308/adaptive-auth-orchestrator` (o Instagram não deixa link clicável na
legenda).

## Assets necessários
| Slide | Asset | Existe? |
|---|---|---|
| 1 | Captura da fila do analista, tema claro, pt-BR, 1080 px de largura | Não: gravar (o GIF tem 960 × 600; serve de rascunho, não de arte final) |
| 5 | Captura do caso de Pix retido com prazo, pontos e CPF mascarado | Não: gravar com `make demo-gif` ou no mock do Playwright |
| 6 | Captura do showback com matriz e orçamentos | Não: gravar |
| 8 | Captura do repositório no GitHub | Não: o PM tira a captura |
| 2, 3, 4, 7 | Arte de texto e diagrama | Desenhar (Canva, Figma ou similar) |

## Fatos usados e onde conferir
- 96 PRs mesclados: `git log --oneline | grep -c "Merge pull request"`.
- 51 ADRs: `docs/architecture/adr/`.
- Fases 0 a 4 antes da release: `CHANGELOG.md`.
- Nenhum LLM na decisão, menos de 300 ms: ADR-0002 e `docs/releases/v0.1.0.md`.
- Custo atribuído a quem disparou: ADR-0003.
- CPF mascarado: ADR-0051; o CPF do caso é o SINTÉTICO de `web/test/fixtures.ts`.
- Pix de R$ 1.500 e "aparelho novo: +20": roteiro do GIF, `web/demo/script.ts`.
