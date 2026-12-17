# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Mestre e jogadores do playtest, sentados à mesa. O mestre descreve o mundo, interpreta personagens secundários e arbitra. Os jogadores criam e interpretam os personagens. O trabalho da sessão é jogar e anotar a regra que quebrou.

## Product Purpose

Sistema das Almas é um RPG de mesa em edição Alpha de playtest. O site, o livro do jogador e o servidor de mesas existem para o grupo criar um personagem, consultar as regras e jogar. Sucesso é uma sessão jogada com o que falhou anotado, não um lançamento público.

## Positioning

Não há raça nem classe. O personagem escolhe raízes em oito domínios e gasta Pontos de Disciplina (PD) para crescer nesses caminhos. Os três pilares — Combate, Mundo e Almas — pesam igual: combate no grid, viagem e ofício, palavra e espírito. O site, o livro e as mesas leem o mesmo catálogo.

## Operating Context

- Uma pessoa é o mestre. As outras são jogadores.
- Ação incerta: d20 + atributo. A proficiência entra quando a ficha tem a raiz de uma disciplina que cobre o pedido. A tabela de perícias só traduz nomes de outros sistemas. O mestre define a CD.
- Criação de personagem cabe em cerca de meia hora: conceito, atributos, uma habilidade geral, disciplinas e equipamento.
- No servidor, o grupo entra pelo Discord. O mestre abre a mesa e manda o link de convite. A ficha do jogador é proposta até o mestre aceitar. Cada um vê a própria ficha; as outras só se o mestre marcar como públicas.
- O mestre vincula a ficha a um Discord user ID. Quem entra com essa conta vira dono no site e pode usar `/ficha` e `/rolar` no servidor Discord.
- Quem está na mesa pode ligar um canal do servidor a ela. Nesse canal, os comandos usam essa mesa sem pedir o nome.
- Rolagem de atributo e perícia sai no feed da mesa, a partir da ficha aceita — pelo site ou pelo slash command. Se o mestre configurou um webhook do Discord, a mesma rolagem vai para lá. Uma imagem da mesa pode trocar o fundo da cena.
- Na ficha, o dono e o mestre usam disciplina e habilidade geral com ação. Cura pede a ficha alvo. O uso gasta PM, aplica PV e entra no feed.
- O mestre pede um dado para uma ficha aceita com jogador associado. O pedido aparece no site e, com webhook, no Discord. Só o dono da ficha rola esse pedido, pelo botão no site ou com `/pedido`.
- O livro do jogador é a edição impressa das regras. O site é a consulta viva.

## Capabilities and Constraints

- Idioma do produto: português.
- Edição atual: Alpha de playtest.
- Fonte das regras: `index.html`. O livro é regenerado a partir do site. O servidor extrai o catálogo com `mesas/scripts/extract_rules.py`.
- Atributos: FOR, DES, CON, INT, SAB, CAR. Nível 1 começa com 10 pontos e teto +4.
- Exatamente uma habilidade geral. Disciplinas exigem o nó pai e os atributos do requisito. A primeira raiz é grátis; raízes extras e os outros nós custam PD.
- Login da mesa só pelo Discord. A ficha do jogador só vale na mesa depois que o mestre aceita. O mestre grava direto e pode transferir a ficha a um Discord user ID.
- Slash commands `/ficha` (ephemeral), `/rolar` (atributo/perícia), `/pedir` (mestre pede dado), `/pedido` (jogador rola o pedido), `/disciplina` (ver catálogo ou minhas por domínio) e `/mesa` (ligar o canal a uma mesa) no Discord; a Interactions Endpoint fica no mesmo servidor FastAPI.
- Na mesa, o dado não usa afinidade. A fórmula é d20 + atributo + proficiência, se a ficha tiver a raiz de uma disciplina que cobre o pedido. O livro ainda descreve afinidade de domínio (+2 fora de combate); essa diferença fica até o texto do livro ser alinhado de propósito.
- Sem preço, licença, depoimento ou data de lançamento público. Não inventar nenhum desses.

## Brand Commitments

Nome: Sistema das Almas. Voz de playtest, não de anúncio: crie, teste as regras, anote o que falhou.

## Evidence on Hand

- Site das regras: `index.html`.
- Livro do jogador: `livro-do-jogador/livro-do-jogador.md`. O PDF sai de `livro-do-jogador/export_pdf.py`.
- Servidor de mesas: `mesas/`.
- Não há preço, licença, depoimento, cliente citado nem data de lançamento no repositório. O bestiário e o kit de one-shot do livro são apêndice de playtest, não um cenário publicado.

## Product Principles

- A mesa é o teste. O produto serve para jogar e registrar a regra que quebrou.
- Um catálogo só. Site, livro e mesas não divergem por conta própria.
- Sem raça e sem classe. O crescimento é raiz, domínio e PD, com Combate, Mundo e Almas no mesmo peso.
- O mestre é a porta. A ficha do jogador conta depois do aceite, e a rolagem usa essa versão.
- O alpha não finge lançamento. Preço, licença, elogio e data ficam de fora até existirem.
