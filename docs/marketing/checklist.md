# Checklist antes de publicar

O PM passa por esta lista antes de cada publicação, no LinkedIn ou no Instagram. Se um item
falhar, a peça não sai até ser corrigida. Agentes não publicam: só rascunham.

## 1. Dados: só sintéticos
- [ ] Nenhum dado pessoal real em texto, imagem, vídeo ou legenda: nome, CPF, telefone,
      e-mail, rosto, placa, endereço.
- [ ] Todo CPF que aparece é o SINTÉTICO do repositório (`web/test/fixtures.ts`) e está
      mascarado (`***.055.433-**`).
- [ ] Nenhuma chave, token ou senha visível, nem as chaves de demonstração (mesmo sendo
      públicas e sintéticas, elas não aparecem em arte).
- [ ] Barra de endereço, abas, notificações e área de trabalho do computador fora da
      captura. Nenhum dado do empregador ou de clientes do PM ao fundo.
- [ ] Nenhuma informação confidencial de empregador atual ou anterior no texto.

## 2. Marcado como sintético
- [ ] Toda imagem ou vídeo do produto tem o selo **"DADOS SINTÉTICOS"** visível.
- [ ] A legenda ou o texto diz que é demonstração com dados sintéticos.

## 3. Marcas
- [ ] Nenhum logotipo, nome ou cor de banco ou fintech real. Os consumidores do produto são
      fictícios (`cards-app`, `pix-app`, `registry-app`).
- [ ] Ferramentas citadas pelo nome só como ferramenta usada (Claude Code, GitHub, Expo),
      sem sugerir parceria ou patrocínio.
- [ ] Nenhuma promessa de "aprovado pelo Banco Central" ou "em produção em banco".

## 4. Afirmações que o repositório sustenta
- [ ] Cada número da peça está na tabela de fatos do [`calendar.md`](calendar.md) ou foi
      conferido no repositório no dia (PRs, ADRs, fases, datas, cobertura).
- [ ] Nada de "pronto para produção" ou "usado por clientes". O certo é "protótipo", "v0.1.0"
      ou "código aberto".
- [ ] Limites conhecidos não são escondidos quando o tema da peça toca neles: sem login no
      painel, fornecedores simulados, exclusão de CPF (LGPD) ainda não feita
      (`docs/releases/v0.1.0.md`).
- [ ] "Sem IA na decisão" é dito como está no ADR-0002: a decisão é determinística; os
      agentes de LLM explicam e sugerem fora do caminho.
- [ ] O papel do PM e o da IA são ditos com honestidade: o PM decidiu o produto e as regras
      e revisou os PRs; os agentes escreveram o código e os testes.

## 5. Links
- [ ] O link do repositório abre: `https://github.com/fav2308/adaptive-auth-orchestrator`.
- [ ] O link da release abre: `https://github.com/fav2308/adaptive-auth-orchestrator/releases/tag/v0.1.0`.
- [ ] No Instagram, o link está na bio (a legenda não tem link clicável).
- [ ] No LinkedIn, o link vai no primeiro comentário ou no corpo, conforme o rascunho do
      `linkedin-storyteller`.

## 6. Acessibilidade
- [ ] Toda imagem tem texto alternativo escrito (campo "texto alternativo" do Instagram e
      do LinkedIn), copiado do rascunho.
- [ ] Todo reel tem legenda queimada com a narração inteira, e as legendas automáticas foram
      revisadas.
- [ ] Contraste do texto sobre a imagem legível no celular; fonte grande o bastante.
- [ ] Hashtags em CamelCase (`#PrevencaoAFraude`), que leitores de tela leem melhor.

## 7. Último olhar
- [ ] Revisão de português (acentos, concordância). Para en-US, revisão separada.
- [ ] A peça bate com o calendário (data, canal, formato) e o status foi atualizado para
      `publicado`, com o link.
