---
name: Sistema das Almas
description: Menu de sessão Materia/FF7 para regras e mesas de playtest
colors:
  ground: "#000000"
  ink: "#f0f0f4"
  label: "#38c8e8"
  label-hi: "#7cf4ff"
  muted: "#b8bccf"
  yellow: "#f0e442"
  red: "#e83838"
  green: "#5ce46c"
  win-tl: "#0000b0"
  win-tr: "#000080"
  win-bl: "#000050"
  win-br: "#000020"
  border-light: "#eceef2"
  border-shadow: "#181a48"
typography:
  display:
    fontFamily: "Reactor7, monospace"
    fontSize: "clamp(1.8em, 6vw, 3em)"
    fontWeight: 400
    lineHeight: 0.95
    letterSpacing: "normal"
  body:
    fontFamily: "Reactor7, monospace"
    fontSize: "clamp(20px, 2.2vw, 26px)"
    fontWeight: 400
    lineHeight: 1.28
    letterSpacing: "normal"
  numeral:
    fontFamily: "\"Mako Num\", \"Press Start 2P\", monospace"
    fontSize: "0.75em"
    fontWeight: 400
    lineHeight: 1.2
    letterSpacing: "-0.04em"
rounded:
  window: "6px"
spacing:
  sm: "8px"
  md: "16px"
  lg: "28px"
components:
  window:
    backgroundColor: "{colors.win-tl}"
    textColor: "{colors.ink}"
    rounded: "{rounded.window}"
    padding: "14px"
  button-primary:
    backgroundColor: "transparent"
    textColor: "{colors.ink}"
    rounded: "{rounded.window}"
    padding: "8px 18px"
  label:
    backgroundColor: "transparent"
    textColor: "{colors.label}"
    typography: "{typography.body}"
---

## Overview

Sistema das Almas usa o pacote `@bruceblay/materia-ui-css` (vendored) como pele padrão do site de regras e do servidor de mesas. O produto continua em português, alpha de playtest; a UI fala a língua de menu de RPG de 1997 (janela bevel, cursor de mão, gauges HP/MP), não de partitura nem de taverna. O seletor de tema também oferece Pico CSS, Water.css, NES.css, 98.css e Bootstrap; cada biblioteca entra só quando o tema correspondente está ativo.

## Colors

Fundo preto (`--mako-ground`). Texto claro com sombra preta dura. Labels ciano. Acentos: amarelo para custo/ênfase, vermelho para erro, verde para pronto. A cor da janela vem dos quatro cantos (`--mako-win-tl/tr/bl/br`), trocáveis pelos temas `mako`, `crimson`, `amethyst`, `midnight`, `gold` ou clássico (azul) sem atributo.

## Typography

Reactor7 para UI e leitura. Numerais em Press Start 2P / Mako Num. Medida de prosa ~65–68ch. Escala do corpo: `clamp(20px, 2.2vw, 26px)` nas regras; mesas um pouco maior para Operate.

## Layout

Shell sticky com marca, navegação horizontal e seletor de tema. Conteúdo em colunas centradas (`min(1180px, 100% − gutters)`). Seções e painéis são `.mako-window`. Mesas wide no editor de ficha (main + status sticky).

## Elevation & Depth

Profundidade vem do bevel de seis camadas da janela Materia e da sombra tipográfica 2px, não de cards com sombra soft. Dialogs usam backdrop `#0009`.

## Shapes

Cantos de janela ~6px. Orbes de disciplina são círculos com borda prata. Evitar pills e radii grandes fora do vocabulário Materia.

## Components

- **Window** (`.mako-window`): painel padrão.
- **Button** (`.mako-button`, ghost/sm/lg): ações.
- **Field** (`.mako-field`, `.mako-input`, `.mako-textarea`, `.mako-field-label`): formulários nativos.
- **Gauge** (`.mako-gauge-*`): PV/PM e medidores de orçamento.
- **Tabs / list / menubar**: wayfinding e seletor de tema.
- **Dialog** (`.mako-dialog-*`): rolagem, disciplina, uso, perk.
- **Alert / badge**: flash e estados.

Tema do usuário: `data-sda-pack` / `data-sda-choice` no `<html>`, persistido em `localStorage` chave `sda-theme` (legado `sda-mako-theme`), compartilhado entre regras e mesas. Materia continua com `data-mako-theme` para as seis cores de janela. CSS de Pico, Water, NES, 98.css e Bootstrap não entra no HTML inicial.

## Do's and Don'ts

- Do: reutilizar classes `.mako-*` antes de inventar chrome.
- Do: manter o seletor de janela acessível no shell.
- Do: preservar contraste do texto claro sobre o gradiente da janela.
- Don't: reintroduzir Shoelace, partitura creme, Y2K neon ou Source Serif/Gloock como identidade.
- Don't: numerar seções com 01/02 decorativo; o heading basta.
- Don't: carregar o pacote React nem SFX neste stack (HTML/Jinja + CSS).
