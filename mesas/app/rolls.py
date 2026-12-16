"""Rolagem de atributo, perícia e ações de monstro."""

from __future__ import annotations

import re

from mesas.app.rules import (
    ATTRS,
    ATTR_NAMES,
    SKILL_BY_ID,
    derive,
    des_penalty,
    monster_special,
    roots_owned,
)

MODES = ("normal", "vantagem", "desvantagem")
_DICE_RE = re.compile(r"^\s*(\d+)d(\d+)([+-]\d+)?\s*$", re.I)


def check_spec(
    payload: dict,
    *,
    kind: str,
    key: str,
    attribute: str,
    mode: str,
) -> dict:
    if mode not in MODES:
        raise ValueError("Modo de rolagem inválido.")
    if attribute not in ATTRS:
        raise ValueError("Atributo inválido.")

    proficiency = 0
    if kind == "attr":
        if key != attribute:
            raise ValueError("Atributo inválido.")
        label = ATTR_NAMES[attribute]
    elif kind == "skill":
        skill = SKILL_BY_ID.get(key)
        if skill is None or attribute not in skill["attributes"]:
            raise ValueError("Perícia inválida.")
        label = skill["name"]
        if any(domain in roots_owned(payload["nodes"]) for domain in skill["domains"]):
            proficiency = derive(payload)["proficiency"]
    else:
        raise ValueError("Rolagem inválida.")
    return {
        "kind": kind,
        "key": key,
        "attribute": attribute,
        "mode": mode,
        "label": label,
        "proficiency": proficiency,
    }


def describe_request(character_name: str, spec: dict) -> tuple[str, str]:
    summary = f"Mestre pediu {spec['label']} para {character_name}"
    if spec["mode"] != "normal":
        summary += f" ({spec['mode']})"
    detail = f"{character_name} rola {spec['label']}"
    if spec["kind"] == "skill":
        detail += f" com {spec['attribute']}"
    detail += ". No site ou com /pedido."
    return summary, detail


def roll_check(
    payload: dict,
    *,
    kind: str,
    key: str,
    attribute: str,
    mode: str,
    rng,
) -> dict:
    spec = check_spec(payload, kind=kind, key=key, attribute=attribute, mode=mode)
    label = spec["label"]
    proficiency = spec["proficiency"]
    count = 2 if mode != "normal" else 1
    dice = [int(rng.randint(1, 20)) for _ in range(count)]
    used = max(dice) if mode == "vantagem" else min(dice)
    raw = int(payload["attrs"][attribute])
    penalty = des_penalty(payload) if attribute == "DES" else 0
    total = used + raw - penalty + proficiency
    return {
        "label": label,
        "mode": mode,
        "dice": dice,
        "used": used,
        "attribute": attribute,
        "attr_raw": raw,
        "penalty": penalty,
        "proficiency": proficiency,
        "total": total,
    }


def describe(character_name: str, result: dict) -> tuple[str, str]:
    if result.get("kind") == "monster_damage":
        parts = " + ".join(str(value) for value in result["dice"])
        detail = f"{result['formula']} ({parts})"
        if result.get("bonus"):
            detail += f" {result['bonus']:+d}"
        detail += f" = {result['total']}"
        summary = f"{character_name} rolou dano · {result['label']}"
        return summary, detail
    if result.get("kind") == "monster_attack":
        dice_txt = ", ".join(str(value) for value in result["dice"])
        detail = f"d20 ({dice_txt})"
        if len(result["dice"]) > 1:
            detail += f" usa {result['used']}"
        detail += f" + {result['bonus']} = {result['total']}"
        summary = f"{character_name} rolou acerto · {result['label']}"
        if result["mode"] != "normal":
            summary += f" ({result['mode']})"
        return summary, detail
    dice_txt = ", ".join(str(value) for value in result["dice"])
    detail = f"d20 ({dice_txt})"
    if len(result["dice"]) > 1:
        detail += f" usa {result['used']}"
    detail += f" + {result['attribute']} {result['attr_raw']}"
    if result["penalty"]:
        detail += f" − {result['penalty']} armadura"
    if result["proficiency"]:
        detail += f" + proficiência {result['proficiency']}"
    detail += f" = {result['total']}"
    summary = f"{character_name} rolou {result['label']}"
    if result["mode"] != "normal":
        summary += f" ({result['mode']})"
    return summary, detail


def _parse_damage(formula: str) -> tuple[int, int, int]:
    match = _DICE_RE.match(formula or "")
    if not match:
        raise ValueError("Fórmula de dano inválida.")
    count = int(match.group(1))
    sides = int(match.group(2))
    bonus = int(match.group(3) or 0)
    if count < 1 or count > 40 or sides not in (4, 6, 8, 10, 12, 20):
        raise ValueError("Fórmula de dano inválida.")
    return count, sides, bonus


def roll_monster(payload: dict, *, special_id: str, what: str, mode: str, rng) -> dict:
    if mode not in MODES:
        raise ValueError("Modo de rolagem inválido.")
    special = monster_special(payload, special_id)
    if special is None:
        raise ValueError("Ação do monstro inválida.")
    label = str(special.get("name") or "Ação")
    if what == "attack":
        if special.get("kind") != "attack":
            raise ValueError("Essa ação não tem acerto.")
        bonus = int(special.get("bonus") or payload.get("attack_bonus") or 0)
        count = 2 if mode != "normal" else 1
        dice = [int(rng.randint(1, 20)) for _ in range(count)]
        used = max(dice) if mode == "vantagem" else min(dice)
        return {
            "kind": "monster_attack",
            "label": label,
            "mode": mode,
            "dice": dice,
            "used": used,
            "bonus": bonus,
            "total": used + bonus,
        }
    if what == "damage":
        formula = str(special.get("damage") or "").strip()
        count, sides, bonus = _parse_damage(formula)
        dice = [int(rng.randint(1, sides)) for _ in range(count)]
        return {
            "kind": "monster_damage",
            "label": label,
            "mode": "normal",
            "dice": dice,
            "formula": f"{count}d{sides}",
            "bonus": bonus,
            "total": sum(dice) + bonus,
        }
    raise ValueError("Escolha acerto ou dano.")
