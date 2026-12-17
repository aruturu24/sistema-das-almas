"""Extrai o catálogo jogável de index.html para mesas/app/rules.json."""

from __future__ import annotations

import json
import re
import sys
import unicodedata
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HTML = ROOT / "index.html"
OUT = Path(__file__).resolve().parents[1] / "app" / "rules.json"

ATTRS = ("FOR", "DES", "CON", "INT", "SAB", "CAR")
REQ_RE = re.compile(r"^REQ\s+(?P<parent>.+?)(?:\s*[·•]\s*(?P<attrs>.*))?$")
ATTR_RE = re.compile(r"\b(FOR|DES|CON|INT|SAB|CAR)\s+(\d+)\b")
ACCENT_RE = re.compile(r"--accent-color:\s*(#[0-9a-fA-F]{3,8})")


def slug(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = text.lower()
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    return text


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def accent_of(style: str) -> str:
    match = ACCENT_RE.search(style or "")
    return match.group(1) if match else ""


def clean_label(text: str) -> str:
    text = norm(text)
    text = re.sub(r"^[^\w]+", "", text, flags=re.UNICODE)
    return text.strip()


class CatalogParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.section: str | None = None
        self.domains: list[dict] = []
        self.domain: dict | None = None
        self.branch: dict | None = None
        self.node: dict | None = None
        self.in_branch_name = False
        self.in_pillar = False
        self.branch_buf: list[str] = []
        self.pillar_buf: list[str] = []
        self.capture: list[tuple[str, str, list[str]]] = []
        self.in_thead = False
        self.row: list[str] | None = None
        self.cell: list[str] | None = None
        self.equip_heading = ""
        self.h3_buf: list[str] | None = None
        self.pericias: list[list[str]] = []
        self.gerais: list[list[str]] = []
        self.weapons: list[list[str]] = []
        self.armors: list[list[str]] = []
        self.actions: dict[int, int] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        amap = {k: (v or "") for k, v in attrs}
        classes = set(amap.get("class", "").split())
        if tag == "section":
            self.section = amap.get("id") or None
            self.equip_heading = ""
        if tag == "thead":
            self.in_thead = True
        if tag == "tbody":
            self.in_thead = False
        if self.section == "disciplinas" and "discipline-card" in classes:
            self.domain = {"name": "", "icon": "", "accent": accent_of(amap.get("style", "")), "branches": []}
            self.domains.append(self.domain)
            self.branch = None
            self.node = None
        if self.section == "disciplinas" and "discipline-icon" in classes and self.domain is not None:
            self.capture.append(("domain-icon", tag, []))
        if self.section == "disciplinas" and "discipline-name" in classes:
            self.capture.append(("domain", tag, []))
        if self.section == "disciplinas" and "branch-name" in classes and self.domain is not None:
            self.branch = {"name": "", "pillar": "", "covers": [], "nodes": []}
            self.domain["branches"].append(self.branch)
            self.in_branch_name = True
            self.branch_buf = []
            self.node = None
        if self.section == "disciplinas" and "branch-covers" in classes and self.branch is not None:
            raw = amap.get("data-covers", "")
            self.branch["covers"] = [part.strip() for part in raw.split("|") if part.strip()]
        if "branch-pillar" in classes and self.in_branch_name:
            self.in_pillar = True
            self.pillar_buf = []
        if self.section == "disciplinas" and "skill-node" in classes and self.branch is not None:
            self.node = {
                "name": "",
                "detail": "",
                "cost_text": "",
                "req": "",
                "icon": "",
                "accent": accent_of(amap.get("style", "")),
            }
            self.branch["nodes"].append(self.node)
        if self.node is not None and "node-icon" in classes:
            self.capture.append(("node-icon", tag, []))
        elif self.node is not None and "sn-name" in classes:
            self.capture.append(("sn-name", tag, []))
        elif self.node is not None and "sn-cost" in classes:
            self.capture.append(("sn-cost", tag, []))
        elif self.node is not None and "sn-req" in classes:
            self.capture.append(("sn-req", tag, []))
        elif self.node is not None and "node-detail" in classes:
            self.capture.append(("node-detail", tag, []))
        if tag == "h3" and self.section == "equipamento":
            self.h3_buf = []
        if tag == "tr" and not self.in_thead and self.section in {
            "pericias",
            "gerais",
            "equipamento",
            "progressao",
        }:
            self.row = []
        if tag in {"td", "th"} and self.row is not None:
            self.cell = []

    def handle_endtag(self, tag: str) -> None:
        if tag == "section":
            self.section = None
            self.domain = None
            self.branch = None
            self.node = None
        if tag == "thead":
            self.in_thead = False
        if self.capture and self.capture[-1][1] == tag:
            kind, _, buf = self.capture.pop()
            text = norm("".join(buf))
            if kind == "domain" and self.domain is not None:
                self.domain["name"] = text
            elif kind == "domain-icon" and self.domain is not None:
                self.domain["icon"] = text
            elif kind == "node-icon" and self.node is not None:
                self.node["icon"] = text
            elif kind == "sn-name" and self.node is not None:
                self.node["name"] = text
            elif kind == "sn-cost" and self.node is not None:
                self.node["cost_text"] = text
            elif kind == "sn-req" and self.node is not None:
                self.node["req"] = text
            elif kind == "node-detail" and self.node is not None:
                self.node["detail"] = text
        if tag == "span" and self.in_pillar:
            if self.branch is not None:
                self.branch["pillar"] = norm("".join(self.pillar_buf))
            self.in_pillar = False
            self.pillar_buf = []
        if tag == "h4" and self.in_branch_name:
            if self.branch is not None:
                self.branch["name"] = clean_label("".join(self.branch_buf))
            self.in_branch_name = False
            self.branch_buf = []
        if tag == "h3" and self.h3_buf is not None:
            self.equip_heading = norm("".join(self.h3_buf))
            self.h3_buf = None
        if tag in {"td", "th"} and self.cell is not None and self.row is not None:
            self.row.append(norm("".join(self.cell)))
            self.cell = None
        if tag == "tr" and self.row is not None:
            if any(self.row):
                self._store_row(self.row)
            self.row = None

    def handle_data(self, data: str) -> None:
        if self.capture:
            self.capture[-1][2].append(data)
            return
        if self.cell is not None:
            self.cell.append(data)
            return
        if self.h3_buf is not None:
            self.h3_buf.append(data)
            return
        if self.in_pillar:
            self.pillar_buf.append(data)
            return
        if self.in_branch_name:
            self.branch_buf.append(data)

    def _store_row(self, row: list[str]) -> None:
        if self.section == "pericias":
            self.pericias.append(row)
        elif self.section == "gerais":
            self.gerais.append(row)
        elif self.section == "equipamento":
            if "Armadura" in self.equip_heading:
                self.armors.append(row)
            else:
                self.weapons.append(row)
        elif self.section == "progressao" and len(row) >= 4:
            level_text = row[0]
            if level_text.isdigit():
                actions = row[3]
                if actions.isdigit():
                    self.actions[int(level_text)] = int(actions)


def parse_req(raw: str) -> tuple[str | None, dict[str, int]]:
    raw = norm(raw)
    if not raw:
        return None, {}
    match = REQ_RE.match(raw)
    if not match:
        raise SystemExit(f"REQ ilegível: {raw}")
    parent = norm(match.group("parent"))
    requires: dict[str, int] = {}
    attrs = match.group("attrs") or ""
    for name, value in ATTR_RE.findall(attrs):
        requires[name] = int(value)
    return parent, requires


def build(parsed: CatalogParser) -> dict:
    errors: list[str] = []
    if len(parsed.domains) != 8:
        errors.append(f"esperava 8 domínios, veio {len(parsed.domains)}")

    domains_out = []
    nodes_by_domain: dict[str, list[dict]] = {}
    for domain in parsed.domains:
        if not domain["name"]:
            errors.append("domínio sem nome")
            continue
        domain_id = slug(domain["name"])
        branches_out = []
        bag: list[dict] = []
        for branch in domain["branches"]:
            if not branch["name"]:
                errors.append(f"ramo sem nome em {domain['name']}")
                continue
            nodes_out = []
            for node in branch["nodes"]:
                if not node["name"]:
                    errors.append(f"nó sem nome em {domain['name']} / {branch['name']}")
                    continue
                parent_name, requires = parse_req(node["req"])
                item = {
                    "id": f"{domain_id}/{slug(node['name'])}",
                    "name": node["name"],
                    "detail": node["detail"],
                    "cost_text": node["cost_text"],
                    "icon": node["icon"],
                    "accent": node["accent"],
                    "is_root": parent_name is None,
                    "parent_name": parent_name,
                    "parent_id": None,
                    "requires": requires,
                    "branch": branch["name"],
                    "domain_id": domain_id,
                }
                nodes_out.append(item)
                bag.append(item)
            covers = list(branch.get("covers") or [])
            if not covers:
                errors.append(f"ramo sem cobertura em {domain['name']} / {branch['name']}")
            branches_out.append(
                {
                    "id": slug(branch["name"]),
                    "name": branch["name"],
                    "pillar": branch["pillar"],
                    "covers": covers,
                    "nodes": nodes_out,
                }
            )
        seen: dict[str, int] = {}
        for item in bag:
            seen[item["id"]] = seen.get(item["id"], 0) + 1
        for item in bag:
            if seen[item["id"]] > 1:
                item["id"] = f"{item['id']}-{slug(item['branch'])}"
        domains_out.append(
            {
                "id": domain_id,
                "name": domain["name"],
                "icon": domain["icon"],
                "accent": domain["accent"],
                "branches": branches_out,
            }
        )
        nodes_by_domain[domain_id] = bag

    for bag in nodes_by_domain.values():
        for item in bag:
            parent_name = item.pop("parent_name")
            if parent_name is None:
                continue
            candidates = [n for n in bag if n["name"] == parent_name]
            if len(candidates) > 1:
                same = [n for n in candidates if n["branch"] == item["branch"]]
                if len(same) == 1:
                    candidates = same
            if len(candidates) != 1:
                errors.append(
                    f"pai '{parent_name}' de {item['id']} achou {len(candidates)} nós"
                )
                continue
            item["parent_id"] = candidates[0]["id"]
            item["is_root"] = False

    generals = []
    for row in parsed.gerais:
        if len(row) < 3 or row[0] in {"Habilidade", ""}:
            continue
        generals.append(
            {
                "id": slug(row[0]),
                "name": row[0],
                "kind": row[1],
                "effect": row[2],
            }
        )

    known_domains = {d["name"]: d["id"] for d in domains_out}
    branches_by_name: dict[str, list[dict]] = {}
    cover_index: dict[str, list[dict]] = {}
    for domain in domains_out:
        for branch in domain["branches"]:
            root = next((node for node in branch["nodes"] if node["is_root"]), None)
            if root is None:
                errors.append(f"ramo sem raiz: {domain['name']} / {branch['name']}")
                continue
            item = {
                "domain_id": domain["id"],
                "domain_name": domain["name"],
                "branch_id": branch["id"],
                "name": branch["name"],
                "root_id": root["id"],
            }
            branches_by_name.setdefault(branch["name"], []).append(item)
            for skill_name in branch["covers"]:
                cover_index.setdefault(skill_name, []).append(item)
    for name, hits in branches_by_name.items():
        if len(hits) > 1:
            errors.append(f"ramo duplicado: {name}")

    skills = []
    used_skill_ids: dict[str, int] = {}
    seen_skill_names: set[str] = set()
    for row in parsed.pericias:
        if len(row) < 4 or row[0] in {"Quando pedirem…", "Quando pedirem..."}:
            continue
        skill_name = row[0]
        listed = [part.strip() for part in row[1].split(" / ") if part.strip()]
        covering = cover_index.get(skill_name, [])
        covering_names = [item["name"] for item in covering]
        if not covering:
            errors.append(f"perícia '{skill_name}' sem disciplina")
        if set(listed) != set(covering_names):
            errors.append(
                f"perícia '{skill_name}' lista {listed} e as disciplinas cobrem {covering_names}"
            )
        attributes = [part.strip() for part in row[2].split("/")]
        for attr in attributes:
            if attr not in ATTRS:
                errors.append(f"perícia '{skill_name}' com atributo '{attr}'")
        domain_names = []
        for domain_name in (part.strip() for part in row[3].replace(" ou ", " / ").split(" / ")):
            if not domain_name:
                continue
            if domain_name not in known_domains:
                errors.append(f"perícia '{skill_name}' com domínio desconhecido '{domain_name}'")
                continue
            domain_names.append(domain_name)
        domain_ids = []
        for item in covering:
            if item["domain_id"] not in domain_ids:
                domain_ids.append(item["domain_id"])
        expected_domains = [known_domains[name] for name in domain_names]
        if set(domain_ids) != set(expected_domains):
            errors.append(
                f"perícia '{skill_name}' domínio {domain_names} não bate com as disciplinas"
            )
        skill_id = slug(skill_name)[:80]
        used_skill_ids[skill_id] = used_skill_ids.get(skill_id, 0) + 1
        if used_skill_ids[skill_id] > 1:
            skill_id = f"{skill_id}-{used_skill_ids[skill_id]}"
        seen_skill_names.add(skill_name)
        skills.append(
            {
                "id": skill_id,
                "name": skill_name,
                "domains": domain_ids,
                "disciplines": [
                    {
                        "domain_id": item["domain_id"],
                        "branch_id": item["branch_id"],
                        "name": item["name"],
                        "root_id": item["root_id"],
                    }
                    for item in covering
                ],
                "attributes": attributes,
                "note": " / ".join(covering_names),
            }
        )
    for skill_name in cover_index:
        if skill_name not in seen_skill_names:
            errors.append(f"cobertura sem linha de lookup: {skill_name}")

    weapons = []
    shield_bonus = 2
    for row in parsed.weapons:
        if len(row) < 4 or row[0] in {"Arma", ""}:
            continue
        if row[0] == "Escudo":
            bonus = re.search(r"\+(\d+)", row[3])
            if not bonus:
                errors.append("escudo sem bônus de CA")
            else:
                shield_bonus = int(bonus.group(1))
            continue
        weapons.append(
            {
                "id": slug(row[0]),
                "name": row[0],
                "damage": row[1],
                "kind": row[2],
                "props": row[3],
            }
        )

    armors = [
        {
            "id": "nenhuma",
            "name": "Nenhuma",
            "bonus_min": 0,
            "bonus_max": 0,
            "des_penalty": 0,
            "for_req": 0,
        }
    ]
    for row in parsed.armors:
        if len(row) < 4 or row[0] in {"Armadura", ""}:
            continue
        bonuses = [int(n) for n in re.findall(r"\+(\d+)", row[1])]
        if len(bonuses) < 2:
            errors.append(f"armadura sem faixa: {row[0]}")
            continue
        penalty = re.search(r"-(\d+)\s*DES", row[2])
        force = re.search(r"FOR\s*(\d+)", row[3])
        name = row[0]
        if name.startswith("Leve"):
            armor_id = "leve"
        elif name.startswith("Média") or name.startswith("Media"):
            armor_id = "media"
        elif name.startswith("Pesada"):
            armor_id = "pesada"
        else:
            errors.append(f"armadura desconhecida: {name}")
            continue
        armors.append(
            {
                "id": armor_id,
                "name": name,
                "bonus_min": min(bonuses),
                "bonus_max": max(bonuses),
                "des_penalty": int(penalty.group(1)) if penalty else 0,
                "for_req": int(force.group(1)) if force else 0,
            }
        )

    if set(parsed.actions) != set(range(1, 21)):
        errors.append(f"ações por nível incompletas: {sorted(parsed.actions)}")
    if not generals:
        errors.append("nenhuma habilidade geral")
    if not skills:
        errors.append("nenhuma perícia")
    if not weapons:
        errors.append("nenhuma arma")
    root_count = sum(1 for bag in nodes_by_domain.values() for n in bag if n["is_root"])
    node_count = sum(len(bag) for bag in nodes_by_domain.values())
    if root_count < 8:
        errors.append(f"poucas raízes: {root_count}")
    if node_count < 40:
        errors.append(f"poucos nós: {node_count}")

    if errors:
        raise SystemExit("\n".join(errors))

    return {
        "attributes": list(ATTRS),
        "actions": {str(level): parsed.actions[level] for level in range(1, 21)},
        "domains": domains_out,
        "generals": generals,
        "skills": skills,
        "weapons": weapons,
        "armors": armors,
        "shield_bonus": shield_bonus,
    }


def main() -> None:
    parser = CatalogParser()
    parser.feed(HTML.read_text(encoding="utf-8"))
    catalog = build(parser)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    nodes = sum(len(b["nodes"]) for d in catalog["domains"] for b in d["branches"])
    print(
        f"{OUT} · {len(catalog['domains'])} domínios · {nodes} nós · "
        f"{len(catalog['generals'])} gerais · {len(catalog['skills'])} perícias"
    )


if __name__ == "__main__":
    sys.exit(main() or 0)
