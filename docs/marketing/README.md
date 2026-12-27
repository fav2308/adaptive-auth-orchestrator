# Marketing: rascunhos para LinkedIn e Instagram

Aqui ficam os **rascunhos** de conteúdo sobre o produto e sobre como ele é construído com
agentes de IA. O público é brasileiro: produto, fraude, fintech e tecnologia. Idioma padrão:
pt-BR. Versão en-US só quando o PM pedir.

## Regra principal: agentes só rascunham, o PM publica
- Nenhum agente faz login, publica, agenda ou responde em conta alguma.
- Os agentes escrevem arquivos neste diretório. O PM revisa, ajusta e publica com as próprias
  mãos.
- Antes de cada publicação, o PM passa pelo [`checklist.md`](checklist.md).
- Tudo o que aparece nas peças é **SINTÉTICO**, e a peça diz isso.

## O que fica onde
| Caminho | O que é | Quem escreve |
|---|---|---|
| [`calendar.md`](calendar.md) | Calendário editorial: data, canal, formato, gancho, asset, dono, status | `social-media` |
| [`checklist.md`](checklist.md) | Checklist antes de publicar | `social-media` |
| [`instagram/`](instagram/) | Roteiros de carrossel e reel, legendas, hashtags, texto alternativo | `social-media` |
| `linkedin/` | Posts e artigos na voz do PM | `linkedin-storyteller` |
| [`../assets/`](../assets/) | GIFs e capturas usados nas peças | coordenador (gravação), PM (aprovação) |

## Vídeo da Orla (app + painel, passo 5.9)
Gravado neste repositório, sem simulador de celular: o app roda como exportação web do Expo
(só para gravar), ao lado do painel do operador, numa pilha local real com dados SINTÉTICOS.

| Arquivo | O que é |
|---|---|
| [`../assets/orla-demo.pt-BR.mp4`](../assets/orla-demo.pt-BR.mp4) | Vídeo em português, cerca de 85 s, 1920 × 1080, 30 fps, H.264, sem áudio |
| [`../assets/orla-demo.mp4`](../assets/orla-demo.mp4) | O mesmo vídeo em inglês (app e painel em inglês) |
| [`../assets/orla-demo.pt-BR.gif`](../assets/orla-demo.pt-BR.gif) | GIF em português, 960 px, mais rápido (1,3×), menos de 5 MB |
| [`../assets/orla-demo.gif`](../assets/orla-demo.gif) | GIF em inglês, o do README |
| [`../assets/orla-demo-simswap.pt-BR.mp4`](../assets/orla-demo-simswap.pt-BR.mp4) | Segunda versão, em português: o cenário `sim_swap` no lugar do `new_wifi` (mesmo formato, sem GIF) |
| [`../assets/orla-demo-simswap.mp4`](../assets/orla-demo-simswap.mp4) | A segunda versão em inglês |

- **Roteiro:** cartão de título ("Orla · Protege sem complicar.") → login num celular novo
  (escolha do cliente, senha 2468, confirmação pelo rosto) → Pix de R$ 50,00 com a senha de
  rotina → painel de demonstração com `new_wifi` (faixa DEMO) → Pix de R$ 1.500,00 com código
  por WhatsApp (123456) → Pix de R$ 2.000,00 retido ("Resposta até HH:MM", valor reservado) →
  no painel, decisões com Origem = Cenário (demo), o selo DEMO e os "Sinais do app" do trace →
  o analista marca o Pix como legítimo → de volta ao app, Pix liberado → cartão final.
- **Roteiro da versão `sim_swap`:** igual até o painel de demonstração, que liga `sim_swap`
  ("operadora: chip trocado há 1 dia") → o mesmo Pix de R$ 1.500,00 pede o rosto em vez do
  código ("Houve uma mudança recente na sua linha de celular ou no seu cadastro.") → Pix de
  R$ 2.000,00 retido → no painel, o selo `DEMO · sim_swap` e, no trace do Pix de R$ 1.500,00,
  a etapa "Troca de SIM" (`days_since_change` 1, `max_days` 7, `excluded_factors` com
  `otp_sms` e `otp_whatsapp`) e o "Fator escolhido" `face_biometrics` com
  `SIM_CHANGED_RECENTLY` → revisão → Pix liberado → cartão final. Sem GIF, para manter o
  repositório leve.
- **Legendas:** queimadas no vídeo, em `demo/captions.mjs` (rascunho do engenheiro mobile; o
  `copywriter` revisa o texto antes de publicar).
- **Para reels (9:16):** o vídeo é 16:9. Corte o celular (à esquerda, cerca de 420 × 880 px)
  ou o painel (à direita, 1280 × 800 px) em vez de ampliar o GIF.
- **Regravar:** `make demo-video` grava as quatro (ou `DEMO_VIDEOS=sim_swap DEMO_LOCALES=pt-BR
  make demo-video`; o que precisa estar instalado está no README da raiz). Horários e ids
  mudam a cada gravação; os nomes, valores e chaves são sempre os mesmos dados sintéticos.
- Nada real aparece: clientes, CPFs mascarados, telefone mascarado e chaves Pix
  (`@exemplo.test`) são fictícios, e a chave de operador nunca sai do servidor do painel.

## Status usados no calendário
- `a escrever`: peça planejada, sem rascunho.
- `rascunho`: texto pronto para revisão do PM.
- `aprovado`: o PM revisou; falta só publicar.
- `publicado`: o PM publicou (anote a data e o link).

## Fontes dos fatos
Todo número de uma peça vem do repositório. Antes de usar, confira em:
`CHANGELOG.md`, `docs/releases/`, `docs/ai-development-log.md`, `docs/architecture/adr/`,
`docs/team/README.md` e `git log`. Se não estiver no repositório, não entra na peça.
