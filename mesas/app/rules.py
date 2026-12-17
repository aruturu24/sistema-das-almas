"""Validação da ficha e números derivados do Sistema das Almas."""

from __future__ import annotations

import json
from pathlib import Path

PATH = Path(__file__).with_name("rules.json")
ATTRS = ("FOR", "DES", "CON", "INT", "SAB", "CAR")
ATTR_NAMES = {
    "FOR": "Força",
    "DES": "Destreza",
    "CON": "Constituição",
    "INT": "Inteligência",
    "SAB": "Sabedoria",
    "CAR": "Carisma",
}
_COST = {1: 1, 2: 1, 3: 1, 4: 2, 5: 2, 6: 3, 7: 3, 8: 4, 9: 5, 10: 6}


class SheetError(Exception):
    def __init__(self, errors: list[str]) -> None:
        super().__init__("; ".join(errors))
        self.errors = errors


def _load() -> dict:
    data = json.loads(PATH.read_text(encoding="utf-8"))
    nodes: dict[str, dict] = {}
    for domain in data["domains"]:
        for branch in domain["branches"]:
            for node in branch["nodes"]:
                if node["id"] in nodes:
                    raise RuntimeError(f"nó duplicado: {node['id']}")
                nodes[node["id"]] = node
    data["_nodes"] = nodes
    return data


CATALOG = _load()
NODES: dict[str, dict] = CATALOG["_nodes"]
DOMAINS: list[dict] = CATALOG["domains"]
SKILLS: list[dict] = CATALOG["skills"]
SKILL_BY_ID = {item["id"]: item for item in SKILLS}
GENERALS = {item["id"]: item for item in CATALOG["generals"]}
WEAPONS = {item["id"]: item for item in CATALOG["weapons"]}
ARMORS = {item["id"]: item for item in CATALOG["armors"]}
ACTIONS = {int(level): value for level, value in CATALOG["actions"].items()}
SHIELD_BONUS = int(CATALOG["shield_bonus"])


def attr_cost(score: int) -> int:
    if score < -10 or score > 10:
        raise ValueError(score)
    if score < 0:
        return -attr_cost(-score)
    return sum(_COST[point] for point in range(1, score + 1))


def attr_budget(level: int) -> int:
    return 10 + (level - 1)


def pd_budget(level: int) -> int:
    return level - 1


def proficiency_bonus(level: int) -> int:
    """+1 nos nv1–2, +2 nos nv3–4, … — nunca igual ao nível."""
    return 1 + (level - 1) // 2


def _as_int(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def payload_from_form(form) -> dict:
    def maybe_int(value: object) -> int | str:
        if isinstance(value, int) and not isinstance(value, bool):
            return value
        text = str("" if value is None else value).strip()
        if text.lstrip("-").isdigit():
            return int(text)
        return text

    attrs = {name: maybe_int(form.get(f"attr_{name}")) for name in ATTRS}
    nodes = []
    seen: set[str] = set()
    for node_id in form.getlist("nodes"):
        if node_id and node_id not in seen:
            seen.add(node_id)
            nodes.append(node_id)
    weapons = []
    seen_weapons: set[str] = set()
    for weapon_id in form.getlist("weapons"):
        if weapon_id and weapon_id not in seen_weapons:
            seen_weapons.add(weapon_id)
            weapons.append(weapon_id)
    return {
        "name": str(form.get("name") or ""),
        "concept": str(form.get("concept") or ""),
        "level": maybe_int(form.get("level")),
        "attrs": attrs,
        "nodes": nodes,
        "general": str(form.get("general") or ""),
        "weapons": weapons,
        "armor": {
            "tier": str(form.get("armor_tier") or "nenhuma"),
            "bonus": maybe_int(form.get("armor_bonus") or 0),
        },
        "shield": str(form.get("shield") or "") == "1",
        "notes": str(form.get("notes") or ""),
    }


def validate(payload: dict) -> dict:
    errors: list[str] = []
    name = str(payload.get("name") or "").strip()
    if not name or len(name) > 80:
        errors.append("Diga o nome do personagem (até 80 letras).")
    concept = str(payload.get("concept") or "").strip()
    if len(concept) > 500:
        errors.append("O conceito passa de 500 letras.")
    notes = str(payload.get("notes") or "").strip()
    if len(notes) > 4000:
        errors.append("As notas passam de 4000 letras.")

    level = _as_int(payload.get("level"))
    if level is None or not 1 <= level <= 20:
        errors.append("Nível fora de 1 a 20.")
        level = None

    raw_attrs = payload.get("attrs") if isinstance(payload.get("attrs"), dict) else {}
    attrs: dict[str, int] = {}
    for name_attr in ATTRS:
        value = _as_int(raw_attrs.get(name_attr))
        if value is None:
            errors.append(f"{name_attr} inválido.")
            attrs[name_attr] = 0
            continue
        if value < -10 or value > 10:
            errors.append(f"{name_attr} fica entre −10 e +10.")
        elif level == 1 and value > 4:
            errors.append(f"{name_attr} no nível 1 não passa de +4.")
        elif level == 1 and value < -4:
            errors.append(f"{name_attr} no nível 1 não passa de −4.")
        attrs[name_attr] = value

    if level is not None and all(isinstance(attrs[name], int) for name in ATTRS):
        spent = 0
        try:
            spent = sum(attr_cost(max(-10, min(10, attrs[name]))) for name in ATTRS)
        except ValueError:
            spent = 0
        budget = attr_budget(level)
        if spent > budget:
            errors.append(f"Atributos gastam {spent} e o orçamento é {budget}.")

    raw_nodes = payload.get("nodes") if isinstance(payload.get("nodes"), list) else []
    nodes: list[str] = []
    seen_nodes: set[str] = set()
    for node_id in raw_nodes:
        if not isinstance(node_id, str) or node_id not in NODES:
            errors.append("Nó desconhecido.")
            continue
        if node_id in seen_nodes:
            continue
        seen_nodes.add(node_id)
        nodes.append(node_id)

    roots = [node_id for node_id in nodes if NODES[node_id]["is_root"]]
    if not roots:
        errors.append("Escolha uma raiz.")
    if level is not None:
        spent_pd = max(0, len(roots) - 1) + (len(nodes) - len(roots))
        budget_pd = pd_budget(level)
        if spent_pd > budget_pd:
            errors.append(f"PD gasta {spent_pd} e o orçamento é {budget_pd}.")

    chosen = set(nodes)
    for node_id in nodes:
        node = NODES[node_id]
        parent = node["parent_id"]
        if parent and parent not in chosen:
            errors.append(f"{node['name']} precisa de {NODES[parent]['name']}.")
        for attr, minimum in node["requires"].items():
            if attrs.get(attr, 0) < minimum:
                errors.append(f"{node['name']} precisa de {attr} {minimum}.")

    general = str(payload.get("general") or "").strip()
    if general not in GENERALS:
        errors.append("Escolha uma habilidade geral.")

    raw_weapons = payload.get("weapons") if isinstance(payload.get("weapons"), list) else []
    weapons: list[str] = []
    for weapon_id in raw_weapons:
        if not isinstance(weapon_id, str) or weapon_id not in WEAPONS:
            errors.append("Arma desconhecida.")
            continue
        if weapon_id not in weapons:
            weapons.append(weapon_id)

    armor_raw = payload.get("armor") if isinstance(payload.get("armor"), dict) else {}
    tier = str(armor_raw.get("tier") or "")
    bonus = _as_int(armor_raw.get("bonus"))
    armor = ARMORS.get(tier)
    if armor is None or bonus is None:
        errors.append("Armadura inválida.")
        tier = "nenhuma"
        bonus = 0
    elif not armor["bonus_min"] <= bonus <= armor["bonus_max"]:
        errors.append("Bônus de armadura fora da faixa.")
    elif armor["for_req"] and attrs.get("FOR", 0) < armor["for_req"]:
        errors.append(f"Armadura pesada precisa de FOR {armor['for_req']}.")

    shield = payload.get("shield")
    if not isinstance(shield, bool):
        errors.append("Escudo inválido.")
        shield = False

    if errors:
        raise SheetError(errors)

    return {
        "name": name,
        "concept": concept,
        "level": level,
        "attrs": attrs,
        "nodes": nodes,
        "general": general,
        "weapons": weapons,
        "armor": {"tier": tier, "bonus": bonus},
        "shield": shield,
        "notes": notes,
    }


def des_penalty(payload: dict) -> int:
    return int(ARMORS[payload["armor"]["tier"]]["des_penalty"])


def roots_owned(node_ids: list[str]) -> set[str]:
    owned: set[str] = set()
    for node_id in node_ids:
        node = NODES.get(node_id)
        if node and node["is_root"]:
            owned.add(node["domain_id"])
    return owned


def derive(payload: dict) -> dict:
    level = int(payload["level"])
    attrs = payload["attrs"]
    penalty = des_penalty(payload)
    des_eff = int(attrs["DES"]) - penalty
    con = int(attrs["CON"])
    per_level = max(1, 5 + con)
    pv = 8 + con + per_level * (level - 1)
    if payload["general"] == "sobrevivente":
        pv += 2
    armor = ARMORS[payload["armor"]["tier"]]
    ca = 10 + des_eff + int(payload["armor"]["bonus"])
    if payload["shield"]:
        ca += SHIELD_BONUS
    if payload["general"] == "pele-dura" and armor["id"] != "pesada":
        ca += 1
    return {
        "pv": pv,
        "pm": int(attrs["INT"]) * 3,
        "ca": ca,
        "actions": ACTIONS[level],
        "proficiency": proficiency_bonus(level),
        "movement": 3 + des_eff // 2,
        "des_effective": des_eff,
        "des_penalty": penalty,
        "armor_name": armor["name"],
        "general_name": GENERALS[payload["general"]]["name"],
        "general_effect": GENERALS[payload["general"]]["effect"],
    }


def is_monster(payload: dict | None) -> bool:
    return isinstance(payload, dict) and payload.get("sheet") == "monster"


def hp_max(payload: dict) -> int:
    if is_monster(payload):
        return int(payload["pv"])
    return int(derive(payload)["pv"])


def current_hp(character: dict, payload: dict) -> int:
    maximum = hp_max(payload)
    raw = character.get("hp")
    if raw is None:
        return maximum
    return max(0, min(int(raw), maximum))


def pm_max(payload: dict) -> int:
    if is_monster(payload):
        return 0
    return int(derive(payload)["pm"])


def current_pm(character: dict, payload: dict) -> int:
    maximum = pm_max(payload)
    raw = character.get("pm")
    if raw is None:
        return maximum
    return max(0, min(int(raw), maximum))


def monster_special(payload: dict, special_id: str) -> dict | None:
    for item in payload.get("specials") or []:
        if item.get("id") == special_id:
            return item
    return None


def sheet_changes(old: dict | None, new: dict) -> list[str]:
    if old is None:
        return ["Ficha nova."]
    lines: list[str] = []
    if old["name"] != new["name"]:
        lines.append(f"Nome: {old['name']} → {new['name']}")
    if old["concept"] != new["concept"]:
        lines.append("Conceito mudou.")
    if old["level"] != new["level"]:
        lines.append(f"Nível: {old['level']} → {new['level']}")
    for attr in ATTRS:
        if old["attrs"][attr] != new["attrs"][attr]:
            lines.append(f"{attr}: {old['attrs'][attr]} → {new['attrs'][attr]}")
    if old["general"] != new["general"]:
        lines.append(
            f"Geral: {GENERALS[old['general']]['name']} → {GENERALS[new['general']]['name']}"
        )
    old_nodes = set(old["nodes"])
    new_nodes = set(new["nodes"])
    for node_id in sorted(new_nodes - old_nodes, key=lambda item: NODES[item]["name"]):
        lines.append(f"Ganhou {NODES[node_id]['name']}.")
    for node_id in sorted(old_nodes - new_nodes, key=lambda item: NODES[item]["name"]):
        lines.append(f"Perdeu {NODES[node_id]['name']}.")
    if old["weapons"] != new["weapons"] or old["armor"] != new["armor"] or old["shield"] != new["shield"]:
        lines.append("Equipamento mudou.")
    if old["notes"] != new["notes"]:
        lines.append("Notas mudaram.")
    return lines or ["Nenhuma diferença."]


def locked_ids(selected: list[str], attrs: dict) -> set[str]:
    chosen = set(selected)
    locked: set[str] = set()
    for node in NODES.values():
        parent = node["parent_id"]
        if parent and parent not in chosen:
            locked.add(node["id"])
            continue
        for attr, minimum in node["requires"].items():
            current = attrs.get(attr, 0)
            if not isinstance(current, int) or isinstance(current, bool) or current < minimum:
                locked.add(node["id"])
                break
    return locked


def _req_label(node: dict) -> str:
    parts: list[str] = []
    parent = NODES.get(node.get("parent_id") or "")
    if parent:
        parts.append(parent["name"])
    parts.extend(f"{key} {value}" for key, value in node["requires"].items())
    return " · ".join(parts)


def branch_trees(nodes: list[dict]) -> list[dict]:
    ids = {node["id"] for node in nodes}
    grouped: dict[str | None, list[dict]] = {}
    for node in nodes:
        parent = node["parent_id"] if node.get("parent_id") in ids else None
        grouped.setdefault(parent, []).append(node)

    def walk(node: dict) -> dict:
        item = dict(node)
        item["req_label"] = _req_label(node)
        item["children"] = [walk(child) for child in grouped.get(node["id"], [])]
        return item

    return [walk(node) for node in grouped.get(None, [])]


def present_domains() -> list[dict]:
    presented = []
    for domain in DOMAINS:
        branches = []
        for branch in domain["branches"]:
            branches.append({**branch, "trees": branch_trees(branch["nodes"])})
        presented.append({**domain, "branches": branches})
    return presented


def skill_covered(payload: dict, skill: dict) -> bool:
    owned = set(payload["nodes"])
    return any(item["root_id"] in owned for item in skill.get("disciplines") or [])


def skill_rows(payload: dict) -> list[dict]:
    prof = derive(payload)["proficiency"]
    rows = []
    for skill in SKILLS:
        has_root = skill_covered(payload, skill)
        rows.append({**skill, "has_root": has_root, "proficiency": prof if has_root else 0})
    return rows
