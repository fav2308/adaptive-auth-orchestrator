# Instagram 02: reel da demonstração do painel

- **Peça 4 do [calendário](../calendar.md)**, quinta 07/01/2027, 19:00 (BRT).
- **Formato:** reel de 40 s, 1080 × 1920 px (9:16), com legenda queimada no vídeo.
- **Status:** rascunho. O PM revisa, grava a narração (ou usa só o texto na tela) e publica.
- **Fonte:** `docs/assets/demo.pt-BR.gif` (960 × 600, 88 s, tema claro, dados SINTÉTICOS).
  O reel usa trechos dele, acelerados.

## Como montar a tela vertical
O painel é de desktop (paisagem). Em vez de cortar a tela e perder o contexto:
- **Faixa de cima (cerca de 500 px):** o texto na tela, em branco sobre `#0b1220`.
- **Meio (1080 × 675 px):** a gravação do painel, ampliada até a largura total. Nas cenas 3
  e 4, um zoom de 1,5× na área indicada.
- **Faixa de baixo:** selo fixo **"DADOS SINTÉTICOS · DEMONSTRAÇÃO"** e o espaço das
  legendas da narração.

Melhor opção, se o coordenador puder gravar: uma nova captura em 1080 px de largura, em
vez de ampliar o GIF de 960 px (ver "Assets necessários").

## Roteiro
| # | Tempo | Cena (gravação de tela) | Texto na tela | Narração |
|---|---|---|---|---|
| 1 | 0–3 s | Caso do Pix retido, com zoom no prazo em contagem regressiva | **Um Pix de R$ 1.500 foi retido.** | "Um Pix de mil e quinhentos reais acabou de ser retido. O que acontece agora?" |
| 2 | 3–7 s | Fila do analista: dois casos, um com 24 minutos | A fila do analista de fraude | "A analista abre a fila. Este caso tem vinte e quatro minutos de prazo." |
| 3 | 7–12 s | Ctrl+K, CPF digitado tecla a tecla, resultado com o CPF mascarado | Busca pelo CPF. Ninguém vê o número inteiro. | "O cliente está na linha. Ela busca pelo CPF, e o número aparece sempre mascarado." |
| 4 | 12–20 s | Caso aberto: "por que o score é N", zoom em "aparelho novo: +20" | Aparelho novo: +20 pontos. Valor alto, conta nova. | "O score explica cada ponto: aparelho novo, valor alto, conta nova. Nada de caixa-preta." |
| 5 | 20–25 s | Escolha "fraude" e diálogo de confirmação; depois "voltar" | Quem decide é a analista. A IA só sugere. | "Quem decide é a analista. Registrar sempre pede confirmação. Aqui é demonstração, então ela volta." |
| 6 | 25–30 s | Trace da decisão: bureau com tempo esgotado em 250 ms, decisão degradada | O bureau caiu? A decisão não abre a porta. | "E se um fornecedor cai? A decisão segue mais cautelosa. Nunca libera no escuro." |
| 7 | 30–36 s | FinOps: showback e barra de orçamento acima do limite | Cada centavo vai para quem gastou. | "Do outro lado, o FinOps vê cada centavo atribuído ao time que gastou, com orçamento e previsão." |
| 8 | 36–40 s | Tela final: fundo escuro, título e "link na bio" | **Feito por um PM com agentes de IA. Código aberto: link na bio.** | "Eu sou PM e construí isso com agentes de IA. O código está no link da bio." |

Tempo total: 40 s. Música: instrumental sem letra, da biblioteca do Instagram, volume baixo
sob a narração.

## Capa do reel
- **Imagem:** cena 4 (os pontos do score), com zoom.
- **Texto da capa:** "Por que esse Pix foi retido?"
- **Alt text da capa:** Tela de um painel de fraude mostrando os pontos de risco de um Pix
  retido, com o título "Por que esse Pix foi retido?" e o selo "dados sintéticos".

## Legenda
```
Um Pix de R$ 1.500 foi retido. Em 40 segundos, o que a analista de fraude vê e decide.

→ busca pelo CPF, sempre mascarado;
→ o score explicado ponto a ponto (aparelho novo: +20);
→ quem decide é a pessoa, a IA só sugere;
→ se um fornecedor cai, a decisão fica mais cautelosa, nunca libera no escuro;
→ e cada centavo de custo vai para o time que o disparou.

Eu sou PM e construí este orquestrador com agentes de IA, do PRD à v0.1.0.

DEMONSTRAÇÃO com dados SINTÉTICOS: o cliente, o CPF e os valores são fictícios.

Código aberto: link na bio.
```

## Hashtags (8)
```
#PrevencaoAFraude #Pix #Fintech #ProductManagement #InteligenciaArtificial #ClaudeCode #AIProductManager #LGPD
```

## Texto alternativo e acessibilidade
- Legenda queimada no vídeo com toda a narração (muita gente assiste sem som).
- Ativar as legendas automáticas do Instagram e revisar o texto gerado.
- Descrição para o campo de acessibilidade: "Gravação de tela de um painel web de
  prevenção a fraude com dados fictícios: uma analista busca um cliente pelo CPF mascarado,
  abre um Pix retido de R$ 1.500, vê os pontos de risco, escolhe fraude e cancela por ser
  demonstração; depois, uma tela de custos por centro de custo com um orçamento estourado."

## Assets necessários
| Cena | Asset | Existe? |
|---|---|---|
| 1–7 | Trechos do `docs/assets/demo.pt-BR.gif` | Sim (960 × 600; serve, mas perde nitidez ao ampliar) |
| 1–7 | Nova gravação em MP4, 1080 px de largura ou mais, pt-BR, tema claro | Não: pedir ao coordenador (`make demo-gif` grava os quadros; falta exportar em MP4 e em resolução maior) |
| 8 | Tela final com título e "link na bio" | Desenhar |
| Capa | Quadro da cena 4 com zoom | Extrair da gravação |
| Narração | Voz do PM | O PM grava (ou publica só com texto na tela) |

## Fatos usados e onde conferir
- Pix de R$ 1.500, 24 minutos, aparelho novo +20, bureau em 250 ms: `web/demo/script.ts`.
- CPF mascarado e busca auditada: ADR-0051.
- O analista decide, o agente sugere: ADR-0039.
- Falha de fornecedor nunca libera em silêncio: `CLAUDE.md` (regra 7) e
  `docs/releases/v0.1.0.md`.
- Custo atribuído a quem disparou: ADR-0003.
