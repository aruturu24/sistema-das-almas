"""Uso de disciplina e habilidade geral na mesa."""

from __future__ import annotations

import re

from mesas.app import rules

_PM = re.compile(r"(\d+)\s*PM")
_ONCE = re.compile(r"1×")
_TWO_ALLIES = re.compile(r"2 aliados", re.I)
_FOUR_ALLIES = re.compile(r"até 4 aliados", re.I)
_ALLY = re.compile(r"aliado", re.I)

HEALS = {
    "voz/elo": {"kind": "dice", "count": 1, "sides": 6, "attr": "CAR", "max_targets": 1, "modes": ("heal", "ask")},
    "voz/cura-espiritual": {"kind": "dice", "count": 2, "sides": 6, "attr": "CAR", "max_targets": 1},
    "voz/cura-maior": {"kind": "dice", "count": 3, "sides": 8, "attr": "CAR", "max_targets": 1},
    "voz/restauracao-completa": {"kind": "full", "max_targets": 1},
    "guarda/sustento": {"kind": "dice", "count": 1, "sides": 4, "attr": "CON", "max_targets": 1},
    "guarda/toque": {"kind": "dice", "count": 1, "sides": 6, "attr": "SAB", "max_targets": 1},
    "guarda/cura-em-massa": {"kind": "dice", "count": 1, "sides": 6, "attr": "SAB", "max_targets": 8},
    "guarda/renascimento": {"kind": "revive", "max_targets": 1},
    "oficio/remedio": {"kind": "dice", "count": 1, "sides": 4, "attr": "SAB", "max_targets": 1},
    "oficio/pomada": {"kind": "dice", "count": 2, "sides": 6, "attr": None, "max_targets": 1},
    "general:segundo-folego": {"kind": "flat", "flat": "level_con", "self": True, "max_targets": 0},
}

PICKS = {
    "general:voz-de-comando": {"max_targets": 1},
    "oficio/banquete": {"max_targets": 4},
}


def pm_cost(cost_text: str | None) -> int:
    match = _PM.search(cost_text or "")
    return int(match.group(1)) if match else 0


def usable_node(node: dict) -> bool:
    cost = (node.get("cost_text") or "").strip()
    detail = node.get("detail") or ""
    if not cost:
        return False
    if cost == "Passivo":
        return bool(_ONCE.search(detail))
    return True


def usable_general(general: dict) -> bool:
    kind = (general.get("kind") or "").strip()
    effect = general.get("effect") or ""
    if kind == "Passivo":
        return bool(_ONCE.search(effect))
    return bool(kind)


def _pick_from_text(text: str) -> dict:
    if _FOUR_ALLIES.search(text):
        return {"pick": True, "self": False, "max_targets": 4}
    if _TWO_ALLIES.search(text):
        return {"pick": True, "self": False, "max_targets": 2}
    if _ALLY.search(text):
        return {"pick": True, "self": False, "max_targets": 1}
    return {"pick": False, "self": False, "max_targets": 0}


def present_node(node: dict) -> dict:
    ability = f"node:{node['id']}"
    usable = usable_node(node)
    heal = HEALS.get(node["id"])
    pick = PICKS.get(node["id"])
    if heal and not heal.get("self"):
        target = {"pick": True, "self": False, "max_targets": int(heal["max_targets"])}
    elif heal and heal.get("self"):
        target = {"pick": False, "self": True, "max_targets": 0}
    elif pick:
        target = {"pick": True, "self": False, "max_targets": int(pick["max_targets"])}
    elif usable:
        target = _pick_from_text(node.get("detail") or "")
    else:
        target = {"pick": False, "self": False, "max_targets": 0}
    modes = list(heal.get("modes") or []) if heal else []
    return {
        "usable": usable,
        "ability": ability,
        "pm": pm_cost(node.get("cost_text")),
        "heal": bool(heal),
        "modes": modes,
        **target,
    }


def present_general(general_id: str) -> dict:
    general = rules.GENERALS[general_id]
    ability = f"general:{general_id}"
    usable = usable_general(general)
    heal = HEALS.get(ability)
    pick = PICKS.get(ability)
    if heal and heal.get("self"):
        target = {"pick": False, "self": True, "max_targets": 0}
    elif heal:
        target = {"pick": True, "self": False, "max_targets": int(heal["max_targets"])}
    elif pick:
        target = {"pick": True, "self": False, "max_targets": int(pick["max_targets"])}
    elif usable:
        target = _pick_from_text(general.get("effect") or "")
    else:
        target = {"pick": False, "self": False, "max_targets": 0}
    return {
        "usable": usable,
        "ability": ability,
        "pm": 0,
        "heal": bool(heal),
        "modes": list(heal.get("modes") or []) if heal else [],
        "name": general["name"],
        "cost_text": general.get("kind") or "",
        "detail": general.get("effect") or "",
        **target,
    }


def _owned(payload: dict, ability: str) -> dict:
    if ability.startswith("node:"):
        node_id = ability.split(":", 1)[1]
        if node_id not in payload.get("nodes", []):
            raise ValueError("Essa disciplina não está na ficha.")
        node = rules.NODES.get(node_id)
        if node is None:
            raise ValueError("Disciplina inválida.")
        spec = present_node(node)
        spec["label"] = node["name"]
        spec["cost_text"] = node.get("cost_text") or ""
        spec["detail"] = node.get("detail") or ""
        spec["heal_spec"] = HEALS.get(node_id)
        return spec
    if ability.startswith("general:"):
        general_id = ability.split(":", 1)[1]
        if payload.get("general") != general_id:
            raise ValueError("Essa habilidade geral não está na ficha.")
        spec = present_general(general_id)
        spec["label"] = spec["name"]
        spec["heal_spec"] = HEALS.get(ability)
        return spec
    raise ValueError("Escolha o que usar.")


def _roll_dice(rng, count: int, sides: int) -> tuple[list[int], int]:
    faces = [int(rng.randint(1, sides)) for _ in range(count)]
    return faces, sum(faces)


def _heal_amount(payload: dict, spec: dict, rng) -> tuple[int, str]:
    kind = spec["kind"]
    if kind == "full":
        return 0, "cura total"
    if kind == "revive":
        return 0, "renascimento"
    if kind == "flat":
        amount = max(0, int(payload["level"]) + int(payload["attrs"]["CON"]))
        return amount, f"nível {payload['level']} + CON {payload['attrs']['CON']:+d} = {amount}"
    faces, total = _roll_dice(rng, int(spec["count"]), int(spec["sides"]))
    shown = "+".join(str(face) for face in faces)
    attr = spec.get("attr")
    if attr:
        bonus = int(payload["attrs"][attr])
        amount = max(0, total + bonus)
        return amount, f"{spec['count']}d{spec['sides']} ({shown}) {bonus:+d} {attr} = {amount}"
    amount = max(0, total)
    return amount, f"{spec['count']}d{spec['sides']} ({shown}) = {amount}"


def _new_hp(heal_spec: dict, current: int, maximum: int, amount: int) -> int:
    kind = heal_spec["kind"]
    if kind == "full":
        return maximum
    if kind == "revive":
        if current != 0:
            raise ValueError("Renascimento pede uma ficha a 0 PV.")
        return max(1, maximum // 2)
    return max(0, min(maximum, current + amount))


def resolve(
    payload: dict,
    caster: dict,
    ability: str,
    *,
    target_ids: list[int],
    sheets: dict[int, dict],
    rng,
    mode: str = "",
) -> dict:
    spec = _owned(payload, ability)
    if not spec["usable"]:
        raise ValueError("Essa habilidade não se usa assim.")
    chosen_mode = mode or ("heal" if spec["modes"] else "")
    if spec["modes"] and chosen_mode not in spec["modes"]:
        raise ValueError("Escolha como usar.")

    cost = int(spec["pm"])
    pm_now = rules.current_pm(caster, payload)
    if cost and pm_now < cost:
        raise ValueError("PM insuficiente.")

    heal_spec = spec["heal_spec"]
    wants_heal = bool(heal_spec) and chosen_mode != "ask"
    ids: list[int] = []
    if spec["self"] and wants_heal:
        ids = [int(caster["id"])]
    elif spec["pick"] and (wants_heal or not spec["modes"] or chosen_mode == "heal"):
        seen: list[int] = []
        for item in target_ids:
            if item not in seen:
                seen.append(item)
        if not seen:
            raise ValueError("Escolha ao menos uma ficha.")
        limit = int(spec["max_targets"] or 0)
        if limit and len(seen) > limit:
            raise ValueError(f"Escolha no máximo {limit} ficha{'s' if limit != 1 else ''}.")
        ids = seen
    elif spec["pick"] and chosen_mode == "ask":
        ids = []

    heals = []
    lines = [spec["detail"]] if spec["detail"] else []
    if chosen_mode == "ask":
        lines.append("Pergunta a espírito residual.")
    if cost:
        lines.append(f"PM {pm_now} → {pm_now - cost}.")

    for target_id in ids:
        sheet = sheets.get(target_id)
        if sheet is None:
            raise ValueError("Essa ficha não está na mesa.")
        name = sheet["name"]
        if wants_heal:
            amount, rolled = _heal_amount(payload, heal_spec, rng)
            new_hp = _new_hp(heal_spec, sheet["hp"], sheet["hp_max"], amount)
            gained = new_hp - sheet["hp"]
            heals.append({"id": target_id, "hp": new_hp, "name": name, "gained": gained})
            lines.append(f"{name}: {rolled}. PV {sheet['hp']} → {new_hp}/{sheet['hp_max']}.")
        else:
            lines.append(f"Alvo: {name}.")

    names = ", ".join(item["name"] for item in heals) if heals else ""
    if chosen_mode == "ask":
        summary = f"{payload['name']} usou {spec['label']}"
    elif names:
        summary = f"{payload['name']} usou {spec['label']} em {names}"
    elif ids:
        summary = f"{payload['name']} usou {spec['label']} em {', '.join(sheets[i]['name'] for i in ids)}"
    else:
        summary = f"{payload['name']} usou {spec['label']}"
    return {
        "summary": summary,
        "detail": " ".join(lines),
        "pm": (pm_now - cost) if cost else None,
        "heals": heals,
        "reload": True,
    }
