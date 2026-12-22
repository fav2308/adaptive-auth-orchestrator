# Calendário editorial: lançamento da v0.1.0 e início da Fase 5

Quatro semanas, de 28/12/2026 a 24/01/2027. LinkedIn e Instagram, 2 a 3 peças por semana no
total. Horários em Brasília (BRT, UTC−3).

- Datas evitadas: 24 e 25/12, 31/12 e 01/01.
- Agentes só rascunham. **O PM publica** (ver [`README.md`](README.md)) e passa antes pelo
  [`checklist.md`](checklist.md).
- Dono do texto: `linkedin-storyteller` escreve o LinkedIn (em `docs/marketing/linkedin/`);
  `social-media` escreve o Instagram (em `docs/marketing/instagram/`).

## Linha narrativa
1. **Semana 1, o lançamento:** existe um produto real, publicado e aberto.
2. **Semana 2, os bastidores:** como um PM construiu isso com agentes de IA.
3. **Semana 3, as escolhas de arquitetura:** nenhum LLM na decisão, custo por consumidor,
   LGPD e CPF.
4. **Semana 4, o que vem agora:** a Fase 5 e o time de agentes de IA.

## Calendário
| # | Data e hora | Canal | Formato | Gancho | Asset | Dono | Status |
|---|---|---|---|---|---|---|---|
| 1 | ter 29/12, 08:30 | LinkedIn | Post com GIF | "Publiquei a v0.1.0 de um orquestrador antifraude que construí com agentes de IA. Do PRD à release, sem pedir um time emprestado." | `docs/assets/demo.pt-BR.gif` | `linkedin-storyteller` | a escrever |
| 2 | qua 30/12, 12:00 | Instagram | Carrossel (8 slides) | "Eu sou PM. Não escrevi o código. E o produto está no ar." | Capturas do painel (ver lista de assets) | `social-media` | rascunho: [`instagram/01-lancamento-v010.md`](instagram/01-lancamento-v010.md) |
| 3 | ter 05/01, 08:30 | LinkedIn | Post (texto + imagem) | "A IA errou. Os testes pegaram. Eu decidi." Os bastidores: plano em passos pequenos, perguntas de negócio com padrão, bugs que a revisão achou | Captura da tabela do `docs/ai-development-log.md` | `linkedin-storyteller` | a escrever |
| 4 | qui 07/01, 19:00 | Instagram | Reel (40 s) | "Um Pix de R$ 1.500 foi retido. Veja o que o analista vê." | Recorte vertical do `demo.pt-BR.gif` (ou nova gravação 9:16) | `social-media` | rascunho: [`instagram/02-reel-demo.md`](instagram/02-reel-demo.md) |
| 5 | ter 12/01, 08:30 | LinkedIn | Carrossel em PDF (documento) | "Por que não coloquei IA generativa na decisão de fraude." Score determinístico + política versionada, p95 abaixo de 300 ms; os agentes de LLM ficam fora do caminho (ADR-0002) | PDF de 6 a 8 páginas com diagrama do fluxo | `linkedin-storyteller` (texto), `social-media` (roteiro das páginas) | a escrever |
| 6 | qua 13/01, 12:00 | Instagram | Carrossel (7 slides) | "Quem pagou esse SMS?" Custo por consumidor: cada centavo vai para quem disparou (ADR-0003) | Captura da tela de showback e do explorador de custos | `social-media` | a escrever: `instagram/03-custo-por-consumidor.md` |
| 7 | qui 14/01, 08:30 | LinkedIn | Post | "O CPF entra. Ninguém vê o número inteiro." CPF selado com AES-256-GCM, índice cego HMAC, busca auditada, exibição mascarada (ADR-0051), e o que ainda falta (exclusão LGPD) | Captura do Ctrl+K com o CPF SINTÉTICO mascarado | `linkedin-storyteller` | a escrever |
| 8 | ter 19/01, 08:30 | LinkedIn | Artigo + post de chamada | "Montei um time de 7 agentes de IA. Eu sou o único humano." Início da Fase 5: app de banco simulado (React Native + Expo) cujos sensores alimentam o orquestrador | Diagrama do time (`docs/team/README.md`) | `linkedin-storyteller` | a escrever |
| 9 | qui 21/01, 19:00 | Instagram | Carrossel (8 slides) | "Meu time não tem ninguém. Tem 7 agentes." Um slide por papel: design, copy, backend, mobile, QA, social, LinkedIn, e o que só o PM decide | Diagrama do time em formato 4:5 | `social-media` | a escrever: `instagram/04-time-de-agentes.md` |

Total: 9 peças (semana 1: 2, semana 2: 2, semana 3: 3, semana 4: 2).

## Por que essa ordem e esses horários
- **LinkedIn abre cada semana (terça, 08:30)** e o Instagram repercute 1 a 2 dias depois. O
  público de produto e fintech lê LinkedIn no começo do expediente, de terça a quinta.
- **Instagram ao meio-dia ou às 19:00**, horários de pausa e de deslocamento.
- **A semana 1 é de feriado.** O alcance tende a ser menor entre o Natal e o Ano-Novo. O
  lançamento sai mesmo assim, porque a release é de 21/12 e a notícia esfria. Alternativa,
  se o PM preferir: trocar as semanas 1 e 2 e lançar em 05/01. Os rascunhos servem nas duas
  ordens.
- **A semana 3 é a mais técnica** e tem 3 peças: é a que mais gera credibilidade com quem
  trabalha com fraude.
- **A semana 4 abre a Fase 5.** Ela fecha esta série e abre a próxima (o app de banco
  simulado), a ser planejada quando o primeiro passo da Fase 5 for entregue.

## Coordenação com o `linkedin-storyteller`
- Uma ideia central por semana nos dois canais. O Instagram não repete o texto do LinkedIn:
  resume em imagem e manda para o link na bio.
- Os fatos usados nas peças vêm da tabela abaixo. Qualquer número novo é conferido no
  repositório antes de entrar.
- Peça 5: o `social-media` escreve o roteiro das páginas do PDF; o `linkedin-storyteller`
  escreve o post que o acompanha.

## Fatos conferidos no repositório (em 22/12/2026)
| Fato | Valor | Onde conferir |
|---|---|---|
| Release v0.1.0 publicada no GitHub | 21/12/2026 | página da release; o `CHANGELOG.md` diz 2026-12-20 (ver nota abaixo) |
| Primeiro commit | 15/12/2026 | `git log --reverse` |
| PRs mesclados até a release e o ajuste seguinte | 96 (#1 a #96) | `git log --oneline \| grep -c "Merge pull request"` |
| ADRs | 51 | `docs/architecture/adr/` |
| Fases entregues antes da release | 0 a 4 | `CHANGELOG.md`, `docs/ai-development-log.md` |
| Nenhum LLM na decisão; p95 abaixo de 300 ms | regra e orçamento de latência | ADR-0002, ADR-0030, `docs/releases/v0.1.0.md` |
| Custo atribuído a quem disparou | regra | ADR-0003 |
| CPF: AES-256-GCM, índice cego HMAC, mascarado, busca auditada | regra | ADR-0051, `docs/releases/v0.1.0.md` |
| Piso de cobertura de testes | 90% | `pyproject.toml` (`fail_under = 90`) |
| Imagens no GHCR (amd64 e arm64) | API e painel | `docs/releases/v0.1.0.md`, ADR-0050 |
| Painel em pt-BR e en-US, tema claro e escuro, tour guiado, Ctrl+K | sim | `docs/releases/v0.1.0.md` |
| Time da Fase 5 | 7 agentes + coordenador + PM | `docs/team/README.md` |

**Nota sobre a data da release:** o `CHANGELOG.md` diz 2026-12-20, a tag foi criada em
19/12 (UTC) e a release foi publicada no GitHub em 21/12. Nas peças, use "publicada em
21/12" ou só "em dezembro". O PM decide se corrige o `CHANGELOG.md`.

**Nota sobre "uma semana":** pelo `git log`, do primeiro commit à release passaram 7 dias.
É um gancho forte, mas o PM deve confirmar que quer usar esse número antes de publicar.
