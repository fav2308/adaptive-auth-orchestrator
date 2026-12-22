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

## Status usados no calendário
- `a escrever`: peça planejada, sem rascunho.
- `rascunho`: texto pronto para revisão do PM.
- `aprovado`: o PM revisou; falta só publicar.
- `publicado`: o PM publicou (anote a data e o link).

## Fontes dos fatos
Todo número de uma peça vem do repositório. Antes de usar, confira em:
`CHANGELOG.md`, `docs/releases/`, `docs/ai-development-log.md`, `docs/architecture/adr/`,
`docs/team/README.md` e `git log`. Se não estiver no repositório, não entra na peça.
