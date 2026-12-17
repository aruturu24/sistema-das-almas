import importlib.util
import json
from pathlib import Path

import pytest

from mesas.app import access, discord_hook, rolls, rules

ROOT = Path(__file__).resolve().parents[1]


def find_node(name: str, domain: str | None = None) -> dict:
    hits = [
        node
        for node in rules.NODES.values()
        if node["name"] == name and (domain is None or node["domain_id"] == domain)
    ]
    assert len(hits) == 1, name
    return hits[0]


def find_skill(prefix: str) -> dict:
    hits = [skill for skill in rules.SKILLS if skill["name"].startswith(prefix)]
    assert len(hits) == 1, prefix
    return hits[0]


def raw_sheet(**overrides) -> dict:
    attrs = {name: 0 for name in rules.ATTRS}
    attrs.update(overrides.pop("attrs", {}))
    payload = {
        "name": "Lia",
        "concept": "anda leve",
        "level": 1,
        "attrs": attrs,
        "nodes": [find_node("Duelista", "corpo")["id"]],
        "general": "sobrevivente",
        "weapons": [],
        "armor": {"tier": "nenhuma", "bonus": 0},
        "shield": False,
        "notes": "",
    }
    payload.update(overrides)
    return payload


def make_sheet(**overrides) -> dict:
    return rules.validate(raw_sheet(**overrides))


def errors_of(**overrides) -> list[str]:
    try:
        rules.validate(raw_sheet(**overrides))
    except rules.SheetError as exc:
        return exc.errors
    return []


class Seq:
    def __init__(self, values):
        self.values = list(values)

    def randint(self, start, end):
        value = self.values.pop(0)
        assert start <= value <= end
        return value


def test_catalog_matches_site():
    path = ROOT / "scripts" / "extract_rules.py"
    spec = importlib.util.spec_from_file_location("extract_rules", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    parser = module.CatalogParser()
    parser.feed(module.HTML.read_text(encoding="utf-8"))
    assert module.build(parser) == json.loads(module.OUT.read_text(encoding="utf-8"))


def test_parents_and_counts():
    assert len(rules.DOMAINS) == 8
    assert len(rules.GENERALS) == 16
    assert rules.ACTIONS[1] == 1
    assert rules.ACTIONS[7] == 7
    assert rules.ACTIONS[8] == 7
    assert rules.ACTIONS[9] == 8
    assert rules.ACTIONS[16] == 10
    lamina = find_node("Lâmina", "corpo")
    assert lamina["parent_id"] == find_node("Duelista", "corpo")["id"]
    assert lamina["requires"] == {"DES": 4}
    punho = find_node("Punho Ascendente", "corpo")
    assert punho["requires"] == {"FOR": 6, "DES": 6}
    for node in rules.NODES.values():
        if node["parent_id"]:
            assert node["parent_id"] in rules.NODES
            assert not node["is_root"]
        else:
            assert node["is_root"]


def test_attribute_cost_matches_the_book():
    assert rules.attr_cost(0) == 0
    assert rules.attr_cost(4) == 5
    assert rules.attr_cost(8) == 17
    assert rules.attr_cost(10) == 28
    assert rules.attr_cost(-1) == -1
    assert rules.attr_cost(-2) == -2
    assert rules.attr_cost(-4) == -5
    sheet = make_sheet(level=1, attrs={"FOR": 4, "DES": 3, "CON": 1, "INT": 1})
    assert sum(rules.attr_cost(sheet["attrs"][name]) for name in rules.ATTRS) == 10


def test_level_one_cap_and_budget():
    assert any("não passa de +4" in error for error in errors_of(attrs={"FOR": 5}))
    assert any("não passa de −4" in error for error in errors_of(attrs={"CAR": -5}))
    later = make_sheet(level=2, attrs={"FOR": 5})
    assert later["attrs"]["FOR"] == 5


def test_negative_attrs_refund_budget():
    sheet = make_sheet(
        attrs={"FOR": 3, "DES": 3, "CON": 2, "INT": 4, "SAB": -1, "CAR": -2},
        nodes=[find_node("Estrategista", "insight")["id"]],
        general="memoria-de-ferro",
    )
    assert sum(rules.attr_cost(sheet["attrs"][name]) for name in rules.ATTRS) == 10
    assert sheet["attrs"]["SAB"] == -1
    assert sheet["attrs"]["CAR"] == -2


def test_pd_roots_and_requirements():
    duelista = find_node("Duelista", "corpo")["id"]
    lamina = find_node("Lâmina", "corpo")["id"]
    berserker = find_node("Berserker", "corpo")["id"]
    assert any("PD gasta" in error for error in errors_of(nodes=[duelista, lamina], attrs={"DES": 4}))
    assert any("precisa de Duelista" in error for error in errors_of(level=2, nodes=[lamina], attrs={"DES": 4}))
    assert any("DES 4" in error for error in errors_of(level=2, nodes=[duelista, lamina], attrs={"DES": 3}))
    ok = make_sheet(level=2, nodes=[duelista, lamina], attrs={"DES": 4})
    assert ok["nodes"] == [duelista, lamina]
    two = make_sheet(level=2, nodes=[duelista, berserker])
    assert two["level"] == 2


def test_derived_stats():
    sheet = make_sheet(attrs={"CON": 2, "DES": 3, "INT": 2, "FOR": 3})
    derived = rules.derive(sheet)
    assert derived["pv"] == 12
    assert derived["pm"] == 6
    assert rules.pm_max(sheet) == 6
    assert rules.current_pm({"pm": None}, sheet) == 6
    assert rules.current_pm({"pm": 2}, sheet) == 2
    assert rules.current_pm({"pm": 99}, sheet) == 6
    assert derived["ca"] == 13
    assert derived["actions"] == 1
    assert derived["proficiency"] == 1
    assert derived["movement"] == 4

    plain = make_sheet(general="lingua-afiada")
    assert rules.derive(plain)["pv"] == 8

    grown = make_sheet(level=2, general="lingua-afiada", attrs={"CON": 0})
    assert rules.derive(grown)["pv"] == 13
    assert rules.derive(grown)["proficiency"] == 1
    assert rules.proficiency_bonus(2) == 1
    assert rules.proficiency_bonus(1) == 1
    assert rules.derive(make_sheet(level=3, general="lingua-afiada"))["proficiency"] == 2
    assert rules.proficiency_bonus(4) == 2
    assert rules.proficiency_bonus(5) == 3

    hide = make_sheet(general="pele-dura", attrs={"DES": 2})
    assert rules.derive(hide)["ca"] == 13
    heavy = make_sheet(
        level=4,
        attrs={"FOR": 4, "DES": 2},
        armor={"tier": "pesada", "bonus": 5},
        general="pele-dura",
    )
    derived_heavy = rules.derive(heavy)
    assert derived_heavy["des_penalty"] == 2
    assert derived_heavy["ca"] == 15
    assert derived_heavy["movement"] == 3
    shielded = make_sheet(shield=True, armor={"tier": "leve", "bonus": 2}, attrs={"DES": 1})
    assert rules.derive(shielded)["ca"] == 15


def test_armor_requirements():
    assert any("FOR 4" in error for error in errors_of(armor={"tier": "pesada", "bonus": 5}, attrs={"FOR": 3}))
    assert any("fora da faixa" in error for error in errors_of(armor={"tier": "media", "bonus": 9}))


def test_rolls():
    corpo = make_sheet(attrs={"FOR": 3, "DES": 4})
    skill = find_skill("Briga")
    out = rolls.roll_check(
        corpo,
        kind="skill",
        key=skill["id"],
        attribute="FOR",
        mode="normal",
        rng=Seq([10]),
    )
    assert out["proficiency"] == 1
    assert out["total"] == 14
    atletismo = rolls.roll_check(
        corpo,
        kind="skill",
        key=find_skill("Atletismo")["id"],
        attribute="FOR",
        mode="normal",
        rng=Seq([10]),
    )
    assert atletismo["proficiency"] == 0
    assert atletismo["total"] == 13
    other = rolls.roll_check(
        corpo,
        kind="skill",
        key=find_skill("Acrobacia")["id"],
        attribute="DES",
        mode="normal",
        rng=Seq([10]),
    )
    assert other["proficiency"] == 0
    assert other["total"] == 14
    ferro = make_sheet(
        nodes=[find_node("Ofício do Ferro", "corpo")["id"]],
        attrs={"FOR": 3, "DES": 4},
    )
    trained = rolls.roll_check(
        ferro,
        kind="skill",
        key=find_skill("Atletismo")["id"],
        attribute="FOR",
        mode="normal",
        rng=Seq([10]),
    )
    assert trained["proficiency"] == 1
    assert trained["total"] == 14
    sombra = make_sheet(nodes=[find_node("Sombra", "trilha")["id"]], attrs={"DES": 4})
    sneak = rolls.roll_check(
        sombra,
        kind="skill",
        key=find_skill("Furtividade")["id"],
        attribute="DES",
        mode="normal",
        rng=Seq([10]),
    )
    assert sneak["proficiency"] == 1
    flip = rolls.roll_check(
        sombra,
        kind="skill",
        key=find_skill("Acrobacia")["id"],
        attribute="DES",
        mode="normal",
        rng=Seq([10]),
    )
    assert flip["proficiency"] == 0
    advantage = rolls.roll_check(
        corpo,
        kind="attr",
        key="FOR",
        attribute="FOR",
        mode="vantagem",
        rng=Seq([4, 15]),
    )
    assert advantage["used"] == 15
    assert advantage["total"] == 18
    disadvantage = rolls.roll_check(
        corpo,
        kind="attr",
        key="FOR",
        attribute="FOR",
        mode="desvantagem",
        rng=Seq([4, 15]),
    )
    assert disadvantage["used"] == 4
    armored = make_sheet(attrs={"DES": 4}, armor={"tier": "media", "bonus": 3})
    des = rolls.roll_check(
        armored,
        kind="attr",
        key="DES",
        attribute="DES",
        mode="normal",
        rng=Seq([10]),
    )
    assert des["total"] == 13
    summary, detail = rolls.describe("Lia", out)
    assert "Lia rolou Briga" in summary
    assert "afinidade" not in detail
    assert "= 14" in detail


def test_performance_accepts_either_domain():
    skill = find_skill("Performance")
    assert skill["domains"] == ["voz", "oficio"]
    assert [item["name"] for item in skill["disciplines"]] == ["Palco", "Artes"]
    palco = make_sheet(nodes=[find_node("Palco", "voz")["id"]], attrs={"CAR": 2})
    result = rolls.roll_check(
        palco,
        kind="skill",
        key=skill["id"],
        attribute="CAR",
        mode="normal",
        rng=Seq([8]),
    )
    assert result["proficiency"] == 1
    assert result["total"] == 11


def test_view_level():
    member = {"table_id": 1, "user_id": 2, "role": "player"}
    gm = {"table_id": 1, "user_id": 9, "role": "gm"}
    own = {"table_id": 1, "owner_user_id": 2, "is_public": 0, "approved_json": "{}"}
    secret = {"table_id": 1, "owner_user_id": 3, "is_public": 0, "approved_json": "{}"}
    public = {"table_id": 1, "owner_user_id": 3, "is_public": 1, "approved_json": "{}"}
    pending_public = {"table_id": 1, "owner_user_id": 3, "is_public": 1, "approved_json": None}
    other_table = {"table_id": 2, "user_id": 2, "role": "player"}
    assert access.view_level(2, member, own) == "all"
    assert access.view_level(2, member, secret) == "none"
    assert access.view_level(2, member, public) == "approved"
    assert access.view_level(2, member, pending_public) == "none"
    assert access.view_level(9, gm, secret) == "all"
    assert access.view_level(2, other_table, own) == "none"
    assert access.can_roll(2, member, own)
    assert not access.can_roll(2, member, public)
    assert access.can_roll(9, gm, public)
    table = {"id": 1, "gm_user_id": 9}
    sheet = {"name": "Lia", "sheet": "player"}
    monster = {"name": "Lobo", "sheet": "monster"}
    gm_sheet = {"table_id": 1, "owner_user_id": 9, "approved_json": "{}"}
    assert access.can_request_roll(gm, own, table, sheet)
    assert not access.can_request_roll(member, own, table, sheet)
    assert not access.can_request_roll(gm, gm_sheet, table, sheet)
    assert not access.can_request_roll(gm, public, table, monster)
    assert access.can_fulfill_request(2, member, own)
    assert not access.can_fulfill_request(9, gm, own)
    assert not access.can_fulfill_request(2, member, public)


def test_request_webhook_mentions_player():
    payload = discord_hook.request_payload("Cais", "Mestre pediu Força para Lia", "Lia rola Força.", "123")
    assert payload["content"].startswith("<@123>")
    assert payload["embeds"][0]["title"] == "Pedido · Cais"


def test_webhook_urls():
    assert discord_hook.normalize_webhook("  ") == ""
    assert discord_hook.normalize_webhook("https://discord.com/api/webhooks/1/abc").endswith("/abc")
    assert "discordapp.com" in discord_hook.normalize_webhook("https://discordapp.com/api/webhooks/9/z")
    for bad in (
        "http://discord.com/api/webhooks/1/abc",
        "https://discord.com.evil.com/api/webhooks/1/abc",
        "https://evil.example/api/webhooks/1/abc",
        "https://user:pass@discord.com/api/webhooks/1/abc",
        "https://discord.com/api/v10/webhooks/1/abc",
    ):
        with pytest.raises(ValueError):
            discord_hook.normalize_webhook(bad)
