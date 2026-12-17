"""Slash commands Discord: /ficha, /rolar, /pedir, /pedido, /disciplina e /mesa via Interactions HTTP."""

from __future__ import annotations

import json
from typing import Any

from nacl.exceptions import BadSignatureError
from nacl.signing import VerifyKey

from mesas.app import access, db, discord_hook, rolls, rules

PING = 1
APPLICATION_COMMAND = 2
APPLICATION_COMMAND_AUTOCOMPLETE = 4
PONG = 1
CHANNEL_MESSAGE = 4
AUTOCOMPLETE_RESULT = 8
EPHEMERAL = 1 << 6
SUB_COMMAND = 1
THREAD_TYPES = {10, 11, 12}

_DOMAIN_BY_ID = {domain["id"]: domain for domain in rules.DOMAINS}
_DOMAIN_CHOICES = [{"name": domain["name"], "value": domain["id"]} for domain in rules.DOMAINS]
_PILLAR_BY_BRANCH: dict[tuple[str, str], str] = {}
for _domain in rules.DOMAINS:
    for _branch in _domain["branches"]:
        _PILLAR_BY_BRANCH[(_domain["id"], _branch["name"])] = _branch.get("pillar") or ""

_MESA_OPTION = {
    "name": "mesa",
    "description": "Escolha a mesa (aparece se você tiver mais de uma ficha)",
    "type": 3,
    "required": False,
    "autocomplete": True,
}

COMMANDS = [
    {
        "name": "ficha",
        "description": "Ver o resumo da sua ficha vinculada",
        "options": [_MESA_OPTION],
    },
    {
        "name": "rolar",
        "description": "Rolar atributo ou perícia da sua ficha",
        "options": [
            {
                "name": "tipo",
                "description": "O que rolar",
                "type": 3,
                "required": True,
                "choices": [
                    {"name": "Atributo", "value": "atributo"},
                    {"name": "Perícia", "value": "pericia"},
                ],
            },
            {
                "name": "alvo",
                "description": "Atributo (FOR…) ou nome da perícia",
                "type": 3,
                "required": True,
                "autocomplete": True,
            },
            {
                "name": "atributo",
                "description": "Atributo da perícia, se ela aceitar mais de um",
                "type": 3,
                "required": False,
                "choices": [{"name": name, "value": name} for name in rules.ATTRS],
            },
            {
                "name": "modo",
                "description": "Normal, vantagem ou desvantagem",
                "type": 3,
                "required": False,
                "choices": [
                    {"name": "Normal", "value": "normal"},
                    {"name": "Vantagem", "value": "vantagem"},
                    {"name": "Desvantagem", "value": "desvantagem"},
                ],
            },
            _MESA_OPTION,
        ],
    },
    {
        "name": "pedir",
        "description": "Pedir um dado para a ficha de um jogador",
        "options": [
            {
                "name": "ficha",
                "description": "Ficha do jogador",
                "type": 3,
                "required": True,
                "autocomplete": True,
            },
            {
                "name": "tipo",
                "description": "O que pedir",
                "type": 3,
                "required": True,
                "choices": [
                    {"name": "Atributo", "value": "atributo"},
                    {"name": "Perícia", "value": "pericia"},
                ],
            },
            {
                "name": "alvo",
                "description": "Atributo (FOR…) ou nome da perícia",
                "type": 3,
                "required": True,
                "autocomplete": True,
            },
            {
                "name": "atributo",
                "description": "Atributo da perícia, se ela aceitar mais de um",
                "type": 3,
                "required": False,
                "choices": [{"name": name, "value": name} for name in rules.ATTRS],
            },
            {
                "name": "modo",
                "description": "Normal, vantagem ou desvantagem",
                "type": 3,
                "required": False,
                "choices": [
                    {"name": "Normal", "value": "normal"},
                    {"name": "Vantagem", "value": "vantagem"},
                    {"name": "Desvantagem", "value": "desvantagem"},
                ],
            },
            _MESA_OPTION,
        ],
    },
    {
        "name": "pedido",
        "description": "Rolar o dado que o mestre pediu para a sua ficha",
        "options": [_MESA_OPTION],
    },
    {
        "name": "disciplina",
        "description": "Ler disciplinas do catálogo ou as da sua ficha",
        "options": [
            {
                "type": SUB_COMMAND,
                "name": "ver",
                "description": "Consultar qualquer disciplina (útil para NPCs)",
                "options": [
                    {
                        "name": "nome",
                        "description": "Nome da disciplina",
                        "type": 3,
                        "required": True,
                        "autocomplete": True,
                    }
                ],
            },
            {
                "type": SUB_COMMAND,
                "name": "minhas",
                "description": "Listar as disciplinas da sua ficha, por domínio",
                "options": [
                    {
                        "name": "dominio",
                        "description": "Filtrar por domínio",
                        "type": 3,
                        "required": False,
                        "choices": _DOMAIN_CHOICES,
                    },
                    _MESA_OPTION,
                ],
            },
        ],
    },
    {
        "name": "mesa",
        "description": "Ligar este canal a uma mesa",
        "options": [
            {
                "type": SUB_COMMAND,
                "name": "vincular",
                "description": "Usar este canal para uma mesa sua",
                "options": [
                    {
                        "name": "mesa",
                        "description": "Mesa à qual você pertence",
                        "type": 3,
                        "required": True,
                        "autocomplete": True,
                    }
                ],
            },
            {
                "type": SUB_COMMAND,
                "name": "desvincular",
                "description": "Tirar a mesa deste canal",
            },
            {
                "type": SUB_COMMAND,
                "name": "ver",
                "description": "Ver a mesa ligada a este canal",
            },
        ],
    },
]


def verify_signature(public_key: str, signature: str, timestamp: str, body: bytes) -> bool:
    if not public_key or not signature or not timestamp:
        return False
    try:
        key = VerifyKey(bytes.fromhex(public_key))
        key.verify(timestamp.encode() + body, bytes.fromhex(signature))
    except (BadSignatureError, ValueError):
        return False
    return True


def _option_map(data: dict) -> dict[str, Any]:
    return {item["name"]: item.get("value") for item in data.get("options") or []}


def _subcommand(data: dict) -> tuple[str | None, dict[str, Any]]:
    for item in data.get("options") or []:
        if item.get("type") == SUB_COMMAND or ("options" in item and "value" not in item):
            return item.get("name"), _option_map(item)
    return None, _option_map(data)


def _focused_option(data: dict) -> tuple[str | None, str, dict[str, Any]]:
    """Retorna (nome_focado, valor_digitado, mapa_de_opções_do_nível)."""
    options = data.get("options") or []
    for item in options:
        if item.get("type") == SUB_COMMAND or ("options" in item and "value" not in item):
            nested = item.get("options") or []
            for sub in nested:
                if sub.get("focused"):
                    return sub.get("name"), str(sub.get("value") or ""), _option_map(item)
            continue
        if item.get("focused"):
            return item.get("name"), str(item.get("value") or ""), _option_map(data)
    return None, "", _option_map(data)


def _filter_choices(items: list[tuple[str, str]], typed: str, *, limit: int = 25) -> list[dict]:
    needle = typed.strip().casefold()
    out: list[dict] = []
    for name, value in items:
        if needle and needle not in name.casefold() and needle not in value.casefold():
            continue
        label = name if len(name) <= 100 else name[:97] + "…"
        out.append({"name": label, "value": value[:100]})
        if len(out) >= limit:
            break
    return out


def _mesa_choices(conn, discord_user_id: str | None, typed: str, *, by_membership: bool = False) -> list[dict]:
    if not discord_user_id:
        return []
    account = db.get_user_by_discord_id(conn, discord_user_id)
    if account is None:
        return []
    pairs: list[tuple[str, str]] = []
    if by_membership:
        for table in db.tables_for_user(conn, account["id"]):
            name = str(table.get("name") or "").strip()
            if name:
                pairs.append((name, str(table["id"])))
        return _filter_choices(pairs, typed)
    owned = [row for row in db.characters_owned_by(conn, account["id"]) if row.get("approved_json")]
    seen: set[str] = set()
    for row in owned:
        name = str(row.get("table_name") or "").strip()
        if not name or name.casefold() in seen:
            continue
        seen.add(name.casefold())
        pairs.append((name, name))
    return _filter_choices(pairs, typed)


def _ficha_choices(conn, discord_user_id: str | None, typed: str, bound: dict | None) -> list[dict]:
    if not discord_user_id:
        return []
    account = db.get_user_by_discord_id(conn, discord_user_id)
    if account is None:
        return []
    tables = [table for table in db.tables_for_user(conn, account["id"]) if table.get("role") == "gm"]
    if bound:
        tables = [table for table in tables if int(table["id"]) == int(bound["table_id"])]
    pairs: list[tuple[str, str]] = []
    for table in tables:
        for character in db.characters_of(conn, table["id"]):
            payload = json.loads(character["approved_json"]) if character.get("approved_json") else None
            if not access.can_request_roll({"role": "gm", "table_id": table["id"], "user_id": account["id"]}, character, table, payload):
                continue
            name = str((payload or {}).get("name") or "").strip()
            if not name:
                continue
            label = name if len(tables) == 1 else f"{name} · {table['name']}"
            pairs.append((label, str(character["id"])))
    return _filter_choices(pairs, typed)


def _alvo_choices(options: dict[str, Any], typed: str) -> list[dict]:
    tipo = str(options.get("tipo") or "")
    pairs: list[tuple[str, str]] = []
    if tipo != "pericia":
        pairs.extend((name, name) for name in rules.ATTRS)
    if tipo != "atributo":
        pairs.extend((skill["name"], skill["name"]) for skill in rules.SKILLS)
    return _filter_choices(pairs, typed)


def _disciplina_nome_choices(typed: str) -> list[dict]:
    pairs = [(node["name"], node["name"]) for node in rules.NODES.values()]
    pairs.sort(key=lambda item: item[0].casefold())
    return _filter_choices(pairs, typed)


def _autocomplete_response(choices: list[dict]) -> dict:
    return {"type": AUTOCOMPLETE_RESULT, "data": {"choices": choices}}


def _discord_user(payload: dict) -> dict | None:
    member = payload.get("member") or {}
    if member.get("user"):
        return member["user"]
    return payload.get("user")


def _domain_name(domain_id: str) -> str:
    domain = _DOMAIN_BY_ID.get(domain_id)
    return domain["name"] if domain else domain_id


def _req_lines(node: dict) -> list[str]:
    lines: list[str] = []
    parent = rules.NODES.get(node.get("parent_id") or "")
    if parent:
        lines.append(f"Pai: {parent['name']}")
    for attr, minimum in (node.get("requires") or {}).items():
        lines.append(f"{attr} {minimum}")
    if node.get("is_root"):
        lines.append("Raiz do domínio")
    return lines or ["Nenhum"]


def _find_nodes(nome: str) -> list[dict]:
    text = nome.strip().casefold()
    if not text:
        return []
    exact = [node for node in rules.NODES.values() if node["name"].casefold() == text or node["id"].casefold() == text]
    if exact:
        return exact
    return [node for node in rules.NODES.values() if text in node["name"].casefold() or text in node["id"].casefold()]


def disciplina_embed(node: dict) -> dict:
    domain = _domain_name(node["domain_id"])
    pillar = _PILLAR_BY_BRANCH.get((node["domain_id"], node["branch"]), "")
    category = f"{domain} · {node['branch']}"
    if pillar:
        category += f" ({pillar})"
    body = [node.get("detail") or "Sem descrição."]
    if node.get("cost_text"):
        body.append(f"**Custo:** {node['cost_text']}")
    body.append("**Requisitos**\n" + "\n".join(f"• {line}" for line in _req_lines(node)))
    return {
        "title": node["name"],
        "description": "\n\n".join(body),
        "footer": {"text": category},
        "color": 0x00F0FF,
    }


def _owned_nodes(sheet: dict, domain_id: str | None = None) -> list[dict]:
    found = []
    for node_id in sheet.get("nodes") or []:
        node = rules.NODES.get(node_id)
        if not node:
            continue
        if domain_id and node["domain_id"] != domain_id:
            continue
        found.append(node)
    return found


def minhas_disciplinas_embeds(sheet: dict, domain_id: str | None = None) -> list[dict]:
    nodes = _owned_nodes(sheet, domain_id)
    if not nodes:
        return []
    grouped: dict[tuple[str, str], list[dict]] = {}
    for node in nodes:
        key = (node["domain_id"], node["branch"])
        grouped.setdefault(key, []).append(node)
    embeds: list[dict] = []
    for domain_key, branch_name in sorted(grouped, key=lambda item: (_domain_name(item[0]), item[1])):
        pillar = _PILLAR_BY_BRANCH.get((domain_key, branch_name), "")
        title = f"{_domain_name(domain_key)} · {branch_name}"
        if pillar:
            title += f" ({pillar})"
        lines = []
        for node in sorted(grouped[(domain_key, branch_name)], key=lambda item: (not item["is_root"], item["name"])):
            req = ", ".join(_req_lines(node))
            detail = node.get("detail") or "—"
            cost = f" · {node['cost_text']}" if node.get("cost_text") else ""
            lines.append(f"**{node['name']}**{cost}\n{detail}\n_Req: {req}_")
        text = "\n\n".join(lines)
        if len(text) > 3900:
            text = text[:3890] + "…"
        embeds.append({"title": title, "description": text, "color": 0x00F0FF})
        if len(embeds) >= 10:
            break
    return embeds


def _channel_context(payload: dict) -> dict:
    channel = payload.get("channel") or {}
    channel_id = str(payload.get("channel_id") or channel.get("id") or "")
    parent_id = str(channel.get("parent_id") or "")
    guild_id = str(payload.get("guild_id") or channel.get("guild_id") or "")
    try:
        channel_type = int(channel["type"]) if channel.get("type") is not None else None
    except (TypeError, ValueError):
        channel_type = None
    bind_id = channel_id
    bind_name = str(channel.get("name") or "") or None
    if channel_type in THREAD_TYPES and parent_id:
        bind_id = parent_id
        bind_name = None
    return {
        "channel_id": channel_id,
        "parent_id": parent_id,
        "guild_id": guild_id,
        "bind_id": bind_id,
        "channel_name": bind_name,
        "type": channel_type,
    }


def _bound_table(conn, payload: dict) -> dict | None:
    ctx = _channel_context(payload)
    for channel_id in (ctx["channel_id"], ctx["parent_id"], ctx["bind_id"]):
        if not channel_id:
            continue
        found = db.get_channel_binding(conn, channel_id)
        if found:
            return found
    return None


def _linked_account(conn, payload: dict) -> tuple[dict | None, dict | None, str | None]:
    user = _discord_user(payload)
    if not user or not user.get("id"):
        return None, None, "Não deu para identificar o Discord."
    account = db.get_user_by_discord_id(conn, str(user["id"]))
    if account is None:
        return user, None, "Nenhuma conta vinculada. Peça ao mestre para vincular sua ficha pelo Discord user ID no site."
    return user, account, None


def _pick_user_table(conn, user_id: int, mesa: str) -> tuple[dict | None, str | None]:
    tables = db.tables_for_user(conn, user_id)
    if not tables:
        return None, "Você ainda não está em nenhuma mesa."
    needle = mesa.strip()
    if not needle:
        names = ", ".join(table["name"] for table in tables)
        return None, f"Informe a mesa. Suas mesas: {names}."
    if needle.isdigit():
        for table in tables:
            if table["id"] == int(needle):
                return table, None
    folded = needle.casefold()
    exact = [table for table in tables if table["name"].casefold() == folded]
    if len(exact) == 1:
        return exact[0], None
    if len(exact) > 1:
        names = ", ".join(f"{table['name']} (#{table['id']})" for table in exact)
        return None, f"Mais de uma mesa com esse nome: {names}."
    partial = [table for table in tables if folded in table["name"].casefold()]
    if len(partial) == 1:
        return partial[0], None
    if len(partial) > 1:
        names = ", ".join(table["name"] for table in partial)
        return None, f"Várias mesas batem. Seja mais específico: {names}."
    names = ", ".join(table["name"] for table in tables)
    return None, f"Você não está nessa mesa. Suas mesas: {names}."


def _pick_character(
    owned: list[dict],
    mesa: str | None,
    *,
    table_id: int | None = None,
    table_name: str | None = None,
) -> tuple[dict | None, str | None]:
    approved = [row for row in owned if row.get("approved_json")]
    if not approved:
        return None, "Nenhuma ficha aprovada vinculada a esta conta. Peça ao mestre para vincular no site."
    if mesa:
        needle = mesa.strip().casefold()
        matched = [
            row
            for row in approved
            if needle in str(row.get("table_name") or "").casefold() or needle == str(row["table_id"])
        ]
        if not matched:
            names = ", ".join(sorted({row["table_name"] for row in approved}))
            return None, f"Nenhuma ficha nessa mesa. Suas mesas: {names}."
        if len(matched) > 1:
            names = ", ".join(f"{row['table_name']} (#{row['id']})" for row in matched)
            return None, f"Mais de uma ficha nessa mesa: {names}."
        return matched[0], None
    if table_id is not None:
        matched = [row for row in approved if int(row["table_id"]) == int(table_id)]
        label = table_name or f"#{table_id}"
        if not matched:
            return None, f"Nenhuma ficha aprovada na mesa {label}."
        if len(matched) > 1:
            names = ", ".join(f"{row['table_name']} (#{row['id']})" for row in matched)
            return None, f"Mais de uma ficha nessa mesa: {names}."
        return matched[0], None
    if len(approved) > 1:
        names = ", ".join(f"{row['table_name']}" for row in approved)
        return None, f"Você tem várias fichas. Informe a opção mesa, ou ligue este canal a uma mesa com /mesa vincular. Mesas: {names}."
    return approved[0], None


def _root_labels(payload: dict) -> str:
    labels = []
    for node_id in payload.get("nodes") or []:
        node = rules.NODES.get(node_id)
        if node and node["is_root"]:
            labels.append(node["name"])
    return ", ".join(labels) if labels else "—"


def _weapon_line(payload: dict) -> str:
    names = [rules.WEAPONS[item]["name"] for item in payload.get("weapons") or [] if item in rules.WEAPONS]
    armor = rules.ARMORS.get((payload.get("armor") or {}).get("tier"), {})
    armor_name = armor.get("name") or "Sem armadura"
    bonus = int((payload.get("armor") or {}).get("bonus") or 0)
    if bonus:
        armor_name = f"{armor_name} (+{bonus})"
    if payload.get("shield"):
        armor_name += " · escudo"
    gear = armor_name
    if names:
        gear += " · " + ", ".join(names)
    return gear


def ficha_embed(character: dict, payload: dict) -> dict:
    description = []
    if payload.get("concept"):
        description.append(payload["concept"])
    if rules.is_monster(payload):
        hp = rules.current_hp(character, payload)
        description.append(
            f"Monstro nv {payload['level']} · PV {hp}/{payload['pv']} · CA {payload['ca']} · "
            f"Ações {payload['actions_pool']} · Acerto +{payload['attack_bonus']} · CD {payload['cd']}"
        )
        lines = []
        for action in payload.get("specials") or []:
            cost = action.get("cost") or ""
            effect = action.get("effect") or ""
            lines.append(f"**{action.get('name')}** ({cost})\n{effect}")
        if lines:
            text = "\n\n".join(lines)
            if len(text) > 3000:
                text = text[:2990] + "…"
            description.append(f"**Ações especiais**\n{text}")
        color = 0xFF6B6B
    else:
        attrs = " · ".join(f"{name} {payload['attrs'][name]:+d}" for name in rules.ATTRS)
        derived = rules.derive(payload)
        hp = rules.current_hp(character, payload)
        pm = rules.current_pm(character, payload)
        description.append(
            f"Nível {payload['level']} · PV {hp}/{derived['pv']} · CA {derived['ca']} · PM {pm}/{derived['pm']} · "
            f"Proficiência +{derived['proficiency']} · Ações {derived['actions']}"
        )
        description.append(f"**Atributos**\n{attrs}")
        description.append(f"**Raízes**\n{_root_labels(payload)}")
        description.append(f"**Equipamento**\n{_weapon_line(payload)}")
        color = 0x00F0FF
    return {
        "title": payload["name"],
        "description": "\n\n".join(description),
        "footer": {"text": character.get("table_name") or f"Mesa #{character['table_id']}"},
        "color": color,
    }


def _message(*, content: str | None = None, embeds: list | None = None, ephemeral: bool = False) -> dict:
    data: dict[str, Any] = {}
    if content:
        data["content"] = content
    if embeds:
        data["embeds"] = embeds
    if ephemeral:
        data["flags"] = EPHEMERAL
    return {"type": CHANNEL_MESSAGE, "data": data}


def _skill_alias(name: str) -> str:
    for sep in (",", ":", "("):
        if sep in name:
            return name.split(sep, 1)[0].strip()
    return name.strip()


def _find_skill(alvo: str) -> dict | None:
    text = alvo.strip().casefold()
    by_id = rules.SKILL_BY_ID.get(alvo.strip())
    if by_id:
        return by_id
    hits = []
    for skill in rules.SKILLS:
        name = skill["name"].casefold()
        alias = _skill_alias(skill["name"]).casefold()
        if name == text or skill["id"].casefold() == text or alias == text:
            return skill
        if name.startswith(text) or alias.startswith(text):
            hits.append(skill)
    if len(hits) == 1:
        return hits[0]
    return None


async def commit_roll(conn, *, table: dict, character: dict, user_id: int, summary: str, detail: str) -> int:
    status = "off"
    if table.get("webhook_url"):
        try:
            await discord_hook.post_webhook(
                table["webhook_url"],
                discord_hook.embed_payload(table["name"], summary, detail),
            )
            status = "ok"
        except Exception:
            status = "fail"
    roll_id = db.add_roll(conn, table["id"], character["id"], user_id, summary, detail, status)
    return roll_id


async def handle_interaction(conn, payload: dict, *, rng) -> dict:
    kind = payload.get("type")
    try:
        kind = int(kind) if kind is not None else None
    except (TypeError, ValueError):
        kind = None
    if kind == PING:
        return {"type": PONG}
    if kind == APPLICATION_COMMAND_AUTOCOMPLETE:
        data = payload.get("data") or {}
        focused, typed, options = _focused_option(data)
        user = _discord_user(payload)
        discord_id = str(user["id"]) if user and user.get("id") else None
        if focused == "mesa":
            by_membership = str(data.get("name") or "") == "mesa"
            return _autocomplete_response(
                _mesa_choices(conn, discord_id, typed, by_membership=by_membership)
            )
        if focused == "alvo":
            return _autocomplete_response(_alvo_choices(options, typed))
        if focused == "ficha":
            return _autocomplete_response(_ficha_choices(conn, discord_id, typed, _bound_table(conn, payload)))
        if focused == "nome":
            return _autocomplete_response(_disciplina_nome_choices(typed))
        return _autocomplete_response([])
    if kind != APPLICATION_COMMAND:
        return _message(content="Interação não suportada.", ephemeral=True)

    data = payload.get("data") or {}
    name = data.get("name")
    bound = _bound_table(conn, payload)

    if name == "mesa":
        return _handle_mesa(conn, payload, data, bound)

    if name == "pedir":
        return await _handle_pedir(conn, payload, data, bound)

    if name == "pedido":
        return await _handle_pedido(conn, payload, data, bound, rng)

    if name == "disciplina":
        sub, options = _subcommand(data)
        if sub == "ver":
            matches = _find_nodes(str(options.get("nome") or ""))
            if not matches:
                return _message(content="Disciplina não encontrada no catálogo.", ephemeral=True)
            if len(matches) > 1:
                listing = "\n".join(
                    f"• {_domain_name(node['domain_id'])} · {node['branch']}: **{node['name']}**"
                    for node in matches[:15]
                )
                extra = "" if len(matches) <= 15 else f"\n… e mais {len(matches) - 15}."
                return _message(
                    content=f"Várias disciplinas batem. Seja mais específico:\n{listing}{extra}",
                    ephemeral=True,
                )
            return _message(embeds=[disciplina_embed(matches[0])])
        if sub == "minhas":
            _user, account, error = _linked_account(conn, payload)
            if error:
                return _message(content=error, ephemeral=True)
            assert account is not None
            owned = db.characters_owned_by(conn, account["id"])
            character, error = _pick_character(
                owned,
                options.get("mesa"),
                table_id=bound["table_id"] if bound and not options.get("mesa") else None,
                table_name=bound["table_name"] if bound else None,
            )
            if error:
                return _message(content=error, ephemeral=True)
            assert character is not None
            sheet = json.loads(character["approved_json"])
            if rules.is_monster(sheet):
                return _message(content="Monstro não tem disciplinas de jogador.", ephemeral=True)
            domain_id = options.get("dominio")
            if domain_id and domain_id not in _DOMAIN_BY_ID:
                return _message(content="Domínio inválido.", ephemeral=True)
            embeds = minhas_disciplinas_embeds(sheet, domain_id)
            if not embeds:
                return _message(content="Essa ficha não tem disciplinas nesse filtro.", ephemeral=True)
            return _message(embeds=embeds, ephemeral=True)
        return _message(content="Use `/disciplina ver` ou `/disciplina minhas`.", ephemeral=True)

    options = _option_map(data)
    _user, account, error = _linked_account(conn, payload)
    if error:
        return _message(content=error, ephemeral=True)
    assert account is not None
    owned = db.characters_owned_by(conn, account["id"])
    character, error = _pick_character(
        owned,
        options.get("mesa"),
        table_id=bound["table_id"] if bound and not options.get("mesa") else None,
        table_name=bound["table_name"] if bound else None,
    )
    if error:
        return _message(content=error, ephemeral=True)
    assert character is not None
    table = {
        "id": character["table_id"],
        "name": character["table_name"],
        "webhook_url": character.get("webhook_url"),
    }
    sheet = json.loads(character["approved_json"])

    if name == "ficha":
        return _message(embeds=[ficha_embed(character, sheet)], ephemeral=True)

    if name == "rolar":
        if rules.is_monster(sheet):
            return _message(
                content="Monstro rola pelas ações especiais na ficha do site (acerto/dano).",
                ephemeral=True,
            )
        tipo = str(options.get("tipo") or "")
        alvo = str(options.get("alvo") or "").strip()
        modo = str(options.get("modo") or "normal")
        try:
            if tipo == "atributo":
                attribute = alvo.upper()
                result = rolls.roll_check(
                    sheet,
                    kind="attr",
                    key=attribute,
                    attribute=attribute,
                    mode=modo,
                    rng=rng,
                )
            elif tipo == "pericia":
                skill = _find_skill(alvo)
                if skill is None:
                    raise ValueError("Perícia inválida.")
                attribute = str(options.get("atributo") or "")
                if not attribute:
                    if len(skill["attributes"]) == 1:
                        attribute = skill["attributes"][0]
                    else:
                        choices = ", ".join(skill["attributes"])
                        raise ValueError(f"Essa perícia pede o atributo: {choices}.")
                result = rolls.roll_check(
                    sheet,
                    kind="skill",
                    key=skill["id"],
                    attribute=attribute.upper(),
                    mode=modo,
                    rng=rng,
                )
            else:
                raise ValueError("Escolha atributo ou perícia.")
        except ValueError as exc:
            return _message(content=str(exc), ephemeral=True)
        summary, detail = rolls.describe(sheet["name"], result)
        await commit_roll(
            conn,
            table=table,
            character=character,
            user_id=account["id"],
            summary=summary,
            detail=detail,
        )
        return _message(
            embeds=[
                {
                    "title": f"Rolagem · {table['name']}",
                    "description": f"**{summary}**\n{detail}",
                    "color": 0x00F0FF,
                }
            ]
        )

    return _message(content="Comando desconhecido.", ephemeral=True)


def _handle_mesa(conn, payload: dict, data: dict, bound: dict | None) -> dict:
    sub, options = _subcommand(data)
    ctx = _channel_context(payload)
    if not ctx["guild_id"] or not ctx["bind_id"]:
        return _message(content="Use este comando no canal do servidor.", ephemeral=True)

    if sub == "ver":
        if not bound:
            return _message(content="Este canal ainda não está ligado a nenhuma mesa.", ephemeral=True)
        return _message(content=f"Este canal está ligado à mesa **{bound['table_name']}**.")

    _user, account, error = _linked_account(conn, payload)
    if error:
        return _message(content=error, ephemeral=True)
    assert account is not None

    if sub == "vincular":
        table, error = _pick_user_table(conn, account["id"], str(options.get("mesa") or ""))
        if error:
            return _message(content=error, ephemeral=True)
        assert table is not None
        if bound:
            if int(bound["table_id"]) == int(table["id"]):
                return _message(content=f"Este canal já está ligado à mesa **{table['name']}**.")
            return _message(
                content=(
                    f"Este canal já está ligado à mesa **{bound['table_name']}**. "
                    "Use `/mesa desvincular` antes de ligar outra."
                ),
                ephemeral=True,
            )
        db.bind_channel(
            conn,
            channel_id=ctx["bind_id"],
            guild_id=ctx["guild_id"],
            table_id=table["id"],
            channel_name=ctx["channel_name"],
            bound_by=account["id"],
        )
        return _message(
            content=(
                f"Este canal ficou ligado à mesa **{table['name']}**. "
                "Os comandos daqui usam essa mesa."
            )
        )

    if sub == "desvincular":
        if not bound:
            return _message(content="Este canal ainda não está ligado a nenhuma mesa.", ephemeral=True)
        if db.membership(conn, bound["table_id"], account["id"]) is None:
            return _message(content="Só quem está na mesa pode desligar este canal.", ephemeral=True)
        db.unbind_channel(conn, bound["channel_id"])
        return _message(content=f"Canal desligado da mesa **{bound['table_name']}**.")

    return _message(content="Use `/mesa vincular`, `/mesa desvincular` ou `/mesa ver`.", ephemeral=True)


def _pick_gm_table(conn, user_id: int, mesa: str | None, bound: dict | None) -> tuple[dict | None, str | None]:
    tables = [table for table in db.tables_for_user(conn, user_id) if table.get("role") == "gm"]
    if not tables:
        return None, "Só o mestre pede dado."
    if mesa:
        table, error = _pick_user_table(conn, user_id, mesa)
        if error:
            return None, error
        assert table is not None
        if table.get("role") != "gm":
            return None, "Só o mestre pede dado nessa mesa."
        return table, None
    if bound:
        for table in tables:
            if int(table["id"]) == int(bound["table_id"]):
                return table, None
        return None, "Só o mestre desta mesa pede dado."
    if len(tables) == 1:
        return tables[0], None
    names = ", ".join(table["name"] for table in tables)
    return None, f"Informe a mesa. Suas mesas de mestre: {names}."


def _pick_request_character(conn, table: dict, ficha: str) -> tuple[dict | None, str | None]:
    needle = ficha.strip()
    if not needle:
        return None, "Informe a ficha do jogador."
    found = []
    member = {"role": "gm", "table_id": table["id"], "user_id": table["gm_user_id"]}
    for character in db.characters_of(conn, table["id"]):
        payload = json.loads(character["approved_json"]) if character.get("approved_json") else None
        if not access.can_request_roll(member, character, table, payload):
            continue
        name = str((payload or {}).get("name") or "")
        if needle.isdigit() and int(needle) == int(character["id"]):
            found.append(character)
        elif needle.casefold() == name.casefold() or needle.casefold() in name.casefold():
            found.append(character)
    if not found:
        return None, "Essa ficha não tem jogador associado, ou ainda não está na mesa."
    exact = [
        character
        for character in found
        if (needle.isdigit() and int(needle) == int(character["id"]))
        or needle.casefold() == str(json.loads(character["approved_json"]).get("name") or "").casefold()
    ]
    chosen = exact or found
    if len(chosen) > 1:
        names = ", ".join(json.loads(character["approved_json"]).get("name") or str(character["id"]) for character in chosen)
        return None, f"Várias fichas batem. Seja mais específico: {names}."
    return chosen[0], None


def _spec_from_options(payload: dict, options: dict[str, Any]) -> dict:
    tipo = str(options.get("tipo") or "")
    alvo = str(options.get("alvo") or "").strip()
    modo = str(options.get("modo") or "normal")
    if tipo == "atributo":
        attribute = alvo.upper()
        return rolls.check_spec(payload, kind="attr", key=attribute, attribute=attribute, mode=modo)
    if tipo == "pericia":
        skill = _find_skill(alvo)
        if skill is None:
            raise ValueError("Perícia inválida.")
        attribute = str(options.get("atributo") or "")
        if not attribute:
            if len(skill["attributes"]) == 1:
                attribute = skill["attributes"][0]
            else:
                choices = ", ".join(skill["attributes"])
                raise ValueError(f"Essa perícia pede o atributo: {choices}.")
        return rolls.check_spec(
            payload,
            kind="skill",
            key=skill["id"],
            attribute=attribute.upper(),
            mode=modo,
        )
    raise ValueError("Escolha atributo ou perícia.")


async def _announce_request(table: dict, character: dict, spec: dict) -> None:
    if not table.get("webhook_url"):
        return
    summary, detail = rolls.describe_request(json.loads(character["approved_json"])["name"], spec)
    try:
        await discord_hook.post_webhook(
            table["webhook_url"],
            discord_hook.request_payload(
                table["name"],
                summary,
                detail,
                str(character.get("owner_discord_id") or ""),
            ),
        )
    except Exception:
        return


async def _handle_pedir(conn, payload: dict, data: dict, bound: dict | None) -> dict:
    _user, account, error = _linked_account(conn, payload)
    if error:
        return _message(content=error, ephemeral=True)
    assert account is not None
    options = _option_map(data)
    table, error = _pick_gm_table(conn, account["id"], options.get("mesa"), bound)
    if error:
        return _message(content=error, ephemeral=True)
    assert table is not None
    character, error = _pick_request_character(conn, table, str(options.get("ficha") or ""))
    if error:
        return _message(content=error, ephemeral=True)
    assert character is not None
    sheet = json.loads(character["approved_json"])
    try:
        spec = _spec_from_options(sheet, options)
    except ValueError as exc:
        return _message(content=str(exc), ephemeral=True)
    db.add_roll_request(
        conn,
        table_id=table["id"],
        character_id=character["id"],
        requested_by=account["id"],
        kind=spec["kind"],
        key=spec["key"],
        attribute=spec["attribute"],
        mode=spec["mode"],
        label=spec["label"],
    )
    full_table = db.get_table(conn, table["id"]) or table
    await _announce_request(full_table, character, spec)
    summary, detail = rolls.describe_request(sheet["name"], spec)
    mention = character.get("owner_discord_id") or ""
    content = f"<@{mention}>" if mention else None
    return _message(
        content=content,
        embeds=[
            {
                "title": f"Pedido · {full_table['name']}",
                "description": f"**{summary}**\n{detail}",
                "color": 0xF0E442,
            }
        ],
    )


async def _handle_pedido(conn, payload: dict, data: dict, bound: dict | None, rng) -> dict:
    _user, account, error = _linked_account(conn, payload)
    if error:
        return _message(content=error, ephemeral=True)
    assert account is not None
    options = _option_map(data)
    owned = db.characters_owned_by(conn, account["id"])
    character, error = _pick_character(
        owned,
        options.get("mesa"),
        table_id=bound["table_id"] if bound and not options.get("mesa") else None,
        table_name=bound["table_name"] if bound else None,
    )
    if error:
        return _message(content=error, ephemeral=True)
    assert character is not None
    member = db.membership(conn, character["table_id"], account["id"])
    if not access.can_fulfill_request(account["id"], member, character):
        return _message(content="Só o jogador desta ficha rola o pedido.", ephemeral=True)
    pending = db.pending_request_for(conn, character["id"])
    if not pending:
        return _message(content="O mestre não pediu dado para esta ficha.", ephemeral=True)
    sheet = json.loads(character["approved_json"])
    try:
        result = rolls.roll_check(
            sheet,
            kind=pending["kind"],
            key=pending["key"],
            attribute=pending["attribute"],
            mode=pending["mode"],
            rng=rng,
        )
    except ValueError as exc:
        return _message(content=str(exc), ephemeral=True)
    table = {
        "id": character["table_id"],
        "name": character["table_name"],
        "webhook_url": character.get("webhook_url"),
    }
    summary, detail = rolls.describe(sheet["name"], result)
    roll_id = await commit_roll(
        conn,
        table=table,
        character=character,
        user_id=account["id"],
        summary=summary,
        detail=detail,
    )
    db.fulfill_roll_request(conn, pending["id"], roll_id)
    return _message(
        embeds=[
            {
                "title": f"Rolagem · {table['name']}",
                "description": f"**{summary}**\n{detail}",
                "color": 0x00F0FF,
            }
        ]
    )
