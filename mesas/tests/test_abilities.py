from mesas.app import abilities, rules


class Seq:
    def __init__(self, values):
        self.values = list(values)

    def randint(self, start, end):
        value = self.values.pop(0)
        assert start <= value <= end
        return value


def find_node(name: str, domain: str) -> dict:
    hits = [node for node in rules.NODES.values() if node["name"] == name and node["domain_id"] == domain]
    assert len(hits) == 1, name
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


def test_elo_and_generals_are_usable():
    elo = abilities.present_node(find_node("Elo", "voz"))
    assert elo["usable"]
    assert elo["pick"]
    assert elo["heal"]
    assert elo["pm"] == 1
    assert elo["modes"] == ["heal", "ask"]
    lamina = abilities.present_node(find_node("Lâmina", "corpo"))
    assert not lamina["usable"]
    sobrevivente = abilities.present_general("sobrevivente")
    assert not sobrevivente["usable"]
    folego = abilities.present_general("segundo-folego")
    assert folego["usable"]
    assert folego["self"]
    assert folego["heal"]
    comando = abilities.present_general("voz-de-comando")
    assert comando["usable"]
    assert comando["pick"]
    frio = abilities.present_general("sangue-frio")
    assert frio["usable"]


def test_elo_heals_chosen_sheet():
    elo = find_node("Elo", "voz")["id"]
    payload = raw_sheet(nodes=[elo], general="sobrevivente", attrs={"CAR": 3, "INT": 2})
    caster = {"id": 1, "hp": 10, "pm": 6}
    sheets = {
        1: {"name": "Lia", "hp": 10, "hp_max": 10},
        2: {"name": "Nox", "hp": 2, "hp_max": 8},
    }
    result = abilities.resolve(
        payload,
        caster,
        f"node:{elo}",
        target_ids=[2],
        sheets=sheets,
        rng=Seq([4]),
        mode="heal",
    )
    assert result["pm"] == 5
    assert result["heals"] == [{"id": 2, "hp": 8, "name": "Nox", "gained": 6}]
    assert "Nox" in result["summary"]
    assert "4" in result["detail"]
