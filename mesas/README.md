# Mesas

Servidor das fichas. O site estático e o livro ficam onde estão. Aqui o grupo entra pelo Discord, o mestre abre a mesa e cada jogador manda a ficha para aprovação.

## Subir

No PowerShell, na raiz do repositório:

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r mesas\requirements.txt
copy mesas\.env.example mesas\.env
```

Edite `mesas\.env`:

1. Abra https://discord.com/developers/applications e crie um app (ou use o mesmo do login).
2. Em OAuth2, coloque o redirect `http://127.0.0.1:8000/auth/discord/callback`.
3. Copie o Client ID e o Client Secret para o `.env`.
4. Em Bot, crie o bot, copie o token para `DISCORD_BOT_TOKEN`.
5. Em General Information, copie a Public Key para `DISCORD_PUBLIC_KEY`.
6. Em General Information → Interactions Endpoint URL, coloque `http://127.0.0.1:8000/discord/interactions` (em produção, a URL pública HTTPS).
7. Troque `SESSION_SECRET` por uma frase longa.

```powershell
.\.venv\Scripts\uvicorn mesas.app.main:app --reload
```

Abra http://127.0.0.1:8000. O cookie fica no navegador por 60 dias.

### Slash commands

Convide o bot com o escopo `applications.commands` (OAuth2 → URL Generator → scopes: `bot` e `applications.commands`).

Com `DISCORD_BOT_TOKEN` no `.env`, o uvicorn também abre o Gateway só para o bot aparecer **online** (slash continua no endpoint HTTP).

Registre os comandos **num só lugar** (guild *ou* global). Os dois juntos duplicam `/ficha` etc.

```powershell
# recomendado em dev / um servidor — aparece na hora
.\.venv\Scripts\python.exe mesas\scripts\register_discord_commands.py --guild SEU_GUILD_ID

# se duplicou, apaga o do guild e deixa só o global (global pode levar ~1h)
.\.venv\Scripts\python.exe mesas\scripts\register_discord_commands.py --clear-guild SEU_GUILD_ID
```

Campos `mesa`, `alvo` (`/rolar` e `/pedir`), `ficha` (`/pedir`) e `nome` (`/disciplina ver`) usam autocomplete (lista clicável).

No canal da sessão, quem está na mesa usa `/mesa vincular`. A partir daí `/ficha`, `/rolar`, `/pedir`, `/pedido` e `/disciplina minhas` usam aquela mesa, sem informar o nome.

Comandos:
- `/ficha` — resumo privado da ficha vinculada
- `/rolar` — atributo ou nome de lookup (público no canal); a proficiência entra se a ficha tiver a raiz da disciplina que cobre o pedido
- `/pedir` — mestre pede um dado para a ficha de um jogador
- `/pedido` — o jogador da ficha rola o dado pedido
- `/disciplina ver nome:…` — consulta qualquer disciplina do catálogo (requisitos + descrição)
- `/disciplina minhas` — disciplinas da sua ficha, agrupadas por domínio (filtro opcional)
- `/mesa vincular` — liga o canal atual a uma mesa sua
- `/mesa ver` — mostra a mesa do canal
- `/mesa desvincular` — solta o canal

## O que o grupo faz

- O mestre cria a mesa e manda o link de convite.
- O jogador cria a ficha. Ela só entra na mesa quando o mestre aceita.
- Cada pessoa vê a própria ficha. As outras, só se o mestre marcar como pública.
- O mestre pode vincular a ficha a um Discord user ID. Quem logar com essa conta passa a ser o dono e usa `/ficha`, `/rolar` e `/disciplina minhas` no Discord.
- Quem está na mesa pode ligar um canal do servidor a ela com `/mesa vincular`. Os comandos desse canal usam essa mesa.
- Rolagem de atributo e perícia sai na mesa. Se o mestre colou um webhook `https://discord.com/api/webhooks/…`, a mesma rolagem vai para o Discord.
- Na ficha aceita, o dono e o mestre abrem a disciplina ou a habilidade geral e usam o que tem ação. Cura, como Elo, pede a ficha de quem recebe. O uso gasta PM, aplica PV e entra no feed.
- O mestre pede um dado na ficha do jogador (site ou `/pedir`). Só vale para ficha aceita com jogador associado. O pedido aparece na mesa, na home do jogador e, se houver webhook, no Discord. Só o dono da ficha rola, pelo botão ou com `/pedido`.
- O fundo padrão é o céu do site. Uma imagem da mesa troca o fundo da ficha na hora.

## Regras

O catálogo vem do `index.html`:

```powershell
python mesas\scripts\extract_rules.py
```

## Testes

```powershell
python -m pytest mesas/tests
```
