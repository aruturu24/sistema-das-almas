---
version: 1
slug: "index-html"
primary_target: "index.html"
related_targets: ["mesas/app/templates/base.html","mesas/app/static/mesa.css","almas-mako.css"]
---

# Site das regras e mesas

Modo: Read no `index.html`; Operate nas telas de `mesas/`. Público: mestre e jogadores do playtest. Ação nas regras: achar o trecho e ler. Ação nas mesas: abrir mesa, ficha, aceitar, rolar. Texto, catálogo, Discord, aprovação e rolagem ficam. A navegação e a pele visual seguem o menu Materia.

## Direction contract

THESIS: A consulta e a mesa são um menu de sessão estilo Materia/FF7, não uma partitura creme e não um site Y2K. Cada bloco de regra ou tarefa é uma janela bevel; a cor da janela é escolha do jogador.

OWN-WORLD: Fundo preto, tinta clara, labels ciano `#38c8e8`, amarelo `#f0e442`. Tipografia Reactor7 / Mako Pixel / Press Start 2P do `@bruceblay/materia-ui-css`. Janelas com bevel prata e gradiente de quatro cantos. Seis temas via `data-mako-theme`: clássico (sem atributo), `mako`, `crimson`, `amethyst`, `midnight`, `gold`.

STORY: A pessoa abre as regras ou a mesa, reconhece o chrome de RPG clássico, troca a cor da janela se quiser, lê ou opera sem sair do vocabulário de menu.

FIRST VIEWPORT: Shell sticky com marca "Sistema das Almas", nav de seções (regras) ou conta (mesas), e controle "Janela · [tema]". Hero/painel principal em `.mako-window`. Interação assinatura: abrir o seletor de Window Color e persistir em `localStorage` (`sda-mako-theme`).

FORM: Menu Materia UI (CSS), pinado pelo usuário. seed: none (unavailable)

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
