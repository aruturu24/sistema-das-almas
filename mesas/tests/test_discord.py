"""Vínculo de ficha e Interactions Discord."""

from __future__ import annotations

import json
import re

from fastapi.testclient import TestClient
from nacl.signing import SigningKey

from mesas.app import db
from mesas.app.main import DiscordConfig, create_app
from mesas.app.rules import SKILLS
from mesas.tests.test_http import Seq, csrf_of, post_form, sheet_fields, sign_in


def make_keys():
    signing = SigningKey.generate()
    return signing, signing.verify_key.encode().hex()


def app_factory(tmp_path, public_key: str = ""):
    return create_app(
        db_path=tmp_path / "discord.db",
        session_secret="test-secret",
        discord=DiscordConfig(public_key=public_key),
    )


def make_user(app, name: str, discord_id: str) -> dict:
    conn = db.connect(app.state.db_path)
    try:
        return db.upsert_discord_user(conn, discord_id, name, None)
    finally:
        conn.close()


def signed_post(client, signing: SigningKey, body: dict, *, bad: bool = False):
    raw = json.dumps(body).encode("utf-8")
    timestamp = "1700000000"
    signature = signing.sign(timestamp.encode() + raw).signature.hex()
    if bad:
        signature = ("0" * 63) + "1"
    return client.post(
        "/discord/interactions",
        content=raw,
        headers={
            "content-type": "application/json",
            "X-Signature-Ed25519": signature,
            "X-Signature-Timestamp": timestamp,
        },
    )


def approve_sheet(client, app, *, gm_discord="gm-d", player_discord="lia-d", table_name="Taverna"):
    gm = make_user(app, "Mestre", gm_discord)
    player = make_user(app, "Lia", player_discord)
    sign_in(client, app, gm["id"])
    created = client.post("/mesas", data={"csrf": csrf_of(client.get("/mesas/nova").text), "name": table_name})
    table_path = created.url.path
    invite = re.search(r"/convite/([A-Za-z0-9_\-]+)", created.text).group(1)
    sign_in(client, app, player["id"])
    client.post(f"/convite/{invite}", data={"csrf": csrf_of(client.get(f"/convite/{invite}").text)})
    made = post_form(
        client,
        f"{table_path}/fichas",
        sheet_fields(csrf_of(client.get(f"{table_path}/fichas/nova").text), attr_FOR="2"),
    )
    sheet_path = made.url.path
    sign_in(client, app, gm["id"])
    client.post(f"{sheet_path}/aprovar", data={"csrf": csrf_of(client.get(sheet_path).text)})
    return gm, player, sheet_path, table_path, invite


def test_link_owner_gm_only(tmp_path):
    app = app_factory(tmp_path)
    with TestClient(app) as client:
        gm, player, sheet_path, _table_path, _invite = approve_sheet(client, app)
        other_id = "987654321098765432"

        sign_in(client, app, player["id"])
        page = client.get(sheet_path)
        assert "Vincular ao Discord" not in page.text
        refused = client.post(
            f"{sheet_path}/vincular",
            data={"csrf": csrf_of(page.text), "discord_id": other_id},
        )
        assert refused.status_code == 403

        sign_in(client, app, gm["id"])
        sheet = client.get(sheet_path)
        assert "Vincular ao Discord" in sheet.text
        linked = client.post(
            f"{sheet_path}/vincular",
            data={"csrf": csrf_of(sheet.text), "discord_id": other_id},
        )
        assert linked.status_code == 200
        assert "Ficha vinculada" in linked.text
        assert other_id in linked.text

        conn = db.connect(app.state.db_path)
        try:
            character = db.get_character(conn, int(sheet_path.rsplit("/", 1)[-1]))
            owner = db.get_user_by_discord_id(conn, other_id)
            assert owner is not None
            assert character["owner_user_id"] == owner["id"]
            assert db.membership(conn, character["table_id"], owner["id"])["role"] == "player"
        finally:
            conn.close()

        sign_in(client, app, owner["id"])
        owned = client.get(sheet_path)
        assert owned.status_code == 200
        assert 'name="roll"' in owned.text


def test_interactions_signature_and_ping(tmp_path):
    signing, public_key = make_keys()
    app = app_factory(tmp_path, public_key=public_key)
    with TestClient(app) as client:
        bad = signed_post(client, signing, {"type": 1}, bad=True)
        assert bad.status_code == 401
        ok = signed_post(client, signing, {"type": 1})
        assert ok.status_code == 200
        assert ok.json() == {"type": 1}


def test_ficha_and_rolar_commands(tmp_path, monkeypatch):
    sent = []

    async def fake(url, payload):
        sent.append((url, payload))

    monkeypatch.setattr("mesas.app.discord_hook.post_webhook", fake)
    signing, public_key = make_keys()
    app = app_factory(tmp_path, public_key=public_key)
    with TestClient(app) as client:
        gm, player, sheet_path, table_path, _invite = approve_sheet(
            client, app, player_discord="111222333444555666"
        )
        sign_in(client, app, gm["id"])
        client.post(
            f"{table_path}/config",
            data={
                "csrf": csrf_of(client.get(table_path).text),
                "name": "Taverna",
                "webhook_url": "https://discord.com/api/webhooks/1/token",
            },
        )

        missing = signed_post(
            client,
            signing,
            {
                "type": 2,
                "data": {"name": "ficha", "options": []},
                "member": {"user": {"id": "999888777666555444"}},
            },
        )
        assert missing.status_code == 200
        assert "vincular" in missing.json()["data"]["content"].casefold()

        ficha = signed_post(
            client,
            signing,
            {
                "type": 2,
                "data": {"name": "ficha", "options": []},
                "member": {"user": {"id": "111222333444555666"}},
            },
        )
        assert ficha.status_code == 200
        body = ficha.json()
        assert body["type"] == 4
        assert body["data"]["flags"] == 64
        embed = body["data"]["embeds"][0]
        assert embed["title"] == "Lia"
        assert "FOR +2" in embed["description"]

        app.state.rng = Seq([15])
        rolled = signed_post(
            client,
            signing,
            {
                "type": 2,
                "data": {
                    "name": "rolar",
                    "options": [
                        {"name": "tipo", "value": "atributo"},
                        {"name": "alvo", "value": "FOR"},
                        {"name": "modo", "value": "normal"},
                    ],
                },
                "member": {"user": {"id": "111222333444555666"}},
            },
        )
        assert rolled.status_code == 200
        roll_body = rolled.json()
        assert "flags" not in roll_body["data"]
        assert "= 17" in roll_body["data"]["embeds"][0]["description"]
        assert sent

        conn = db.connect(app.state.db_path)
        try:
            character_id = int(sheet_path.rsplit("/", 1)[-1])
            rows = db.recent_rolls(conn, db.get_character(conn, character_id)["table_id"])
            assert rows and rows[0]["summary"].startswith("Lia rolou")
            assert rows[0]["discord_status"] == "ok"
        finally:
            conn.close()

        skill = next(item for item in SKILLS if len(item["attributes"]) == 1)
        app.state.rng = Seq([10])
        skill_roll = signed_post(
            client,
            signing,
            {
                "type": 2,
                "data": {
                    "name": "rolar",
                    "options": [
                        {"name": "tipo", "value": "pericia"},
                        {"name": "alvo", "value": skill["name"]},
                    ],
                },
                "member": {"user": {"id": "111222333444555666"}},
            },
        )
        assert skill_roll.status_code == 200
        detail = skill_roll.json()["data"]["embeds"][0]["description"]
        assert "Lia rolou" in detail
        assert skill["name"] in detail


def test_disciplina_ver_and_minhas(tmp_path):
    signing, public_key = make_keys()
    app = app_factory(tmp_path, public_key=public_key)
    with TestClient(app) as client:
        catalog = signed_post(
            client,
            signing,
            {
                "type": 2,
                "data": {
                    "name": "disciplina",
                    "options": [
                        {
                            "type": 1,
                            "name": "ver",
                            "options": [{"name": "nome", "value": "Lâmina"}],
                        }
                    ],
                },
                "member": {"user": {"id": "000000000000000001"}},
            },
        )
        assert catalog.status_code == 200
        body = catalog.json()
        assert "flags" not in body["data"]
        embed = body["data"]["embeds"][0]
        assert embed["title"] == "Lâmina"
        assert "crítico" in embed["description"].casefold() or "19" in embed["description"]
        assert "DES 4" in embed["description"]
        assert "Pai:" in embed["description"]
        assert "Corpo" in embed["footer"]["text"]

        missing = signed_post(
            client,
            signing,
            {
                "type": 2,
                "data": {
                    "name": "disciplina",
                    "options": [
                        {
                            "type": 1,
                            "name": "ver",
                            "options": [{"name": "nome", "value": "xyz-inexistente"}],
                        }
                    ],
                },
                "user": {"id": "000000000000000001"},
            },
        )
        assert "não encontrada" in missing.json()["data"]["content"].casefold()

        _gm, _player, _sheet_path, _table_path, _invite = approve_sheet(
            client, app, player_discord="111222333444555666"
        )
        mine = signed_post(
            client,
            signing,
            {
                "type": 2,
                "data": {
                    "name": "disciplina",
                    "options": [
                        {
                            "type": 1,
                            "name": "minhas",
                            "options": [{"name": "dominio", "value": "corpo"}],
                        }
                    ],
                },
                "member": {"user": {"id": "111222333444555666"}},
            },
        )
        assert mine.status_code == 200
        mine_body = mine.json()
        assert mine_body["data"]["flags"] == 64
        assert mine_body["data"]["embeds"][0]["title"].startswith("Corpo")
        assert "Duelista" in mine_body["data"]["embeds"][0]["description"]


def test_autocomplete_mesa_alvo_nome(tmp_path):
    signing, public_key = make_keys()
    app = app_factory(tmp_path, public_key=public_key)
    with TestClient(app) as client:
        _gm, _player, _sheet_path, _table_path, _invite = approve_sheet(
            client, app, player_discord="111222333444555666", table_name="Taverna"
        )
        mesa = signed_post(
            client,
            signing,
            {
                "type": 4,
                "data": {
                    "name": "ficha",
                    "options": [{"name": "mesa", "value": "tav", "focused": True}],
                },
                "member": {"user": {"id": "111222333444555666"}},
            },
        )
        assert mesa.status_code == 200
        assert mesa.json() == {
            "type": 8,
            "data": {"choices": [{"name": "Taverna", "value": "Taverna"}]},
        }

        alvo = signed_post(
            client,
            signing,
            {
                "type": 4,
                "data": {
                    "name": "rolar",
                    "options": [
                        {"name": "tipo", "value": "atributo"},
                        {"name": "alvo", "value": "FO", "focused": True},
                    ],
                },
                "member": {"user": {"id": "111222333444555666"}},
            },
        )
        assert alvo.json()["data"]["choices"] == [{"name": "FOR", "value": "FOR"}]

        nome = signed_post(
            client,
            signing,
            {
                "type": 4,
                "data": {
                    "name": "disciplina",
                    "options": [
                        {
                            "type": 1,
                            "name": "ver",
                            "options": [{"name": "nome", "value": "Lâmi", "focused": True}],
                        }
                    ],
                },
                "user": {"id": "000000000000000001"},
            },
        )
        names = [item["name"] for item in nome.json()["data"]["choices"]]
        assert "Lâmina" in names


def guild_payload(body: dict, *, channel_id: str, guild_id: str = "guild-1", **channel) -> dict:
    payload = {
        **body,
        "guild_id": guild_id,
        "channel_id": channel_id,
        "channel": {"id": channel_id, "guild_id": guild_id, "name": channel.pop("name", "sessao"), "type": channel.pop("type", 0), **channel},
    }
    return payload


def mesa_command(sub: str, options: list | None = None) -> dict:
    item = {"type": 1, "name": sub}
    if options:
        item["options"] = options
    return {"name": "mesa", "options": [item]}


def second_sheet(client, app, gm, player, *, table_name: str, sheet_name: str):
    sign_in(client, app, gm["id"])
    created = client.post("/mesas", data={"csrf": csrf_of(client.get("/mesas/nova").text), "name": table_name})
    table_path = created.url.path
    invite = re.search(r"/convite/([A-Za-z0-9_\-]+)", created.text).group(1)
    sign_in(client, app, player["id"])
    client.post(f"/convite/{invite}", data={"csrf": csrf_of(client.get(f"/convite/{invite}").text)})
    made = post_form(
        client,
        f"{table_path}/fichas",
        sheet_fields(csrf_of(client.get(f"{table_path}/fichas/nova").text), name=sheet_name, attr_FOR="1"),
    )
    sheet_path = made.url.path
    sign_in(client, app, gm["id"])
    client.post(f"{sheet_path}/aprovar", data={"csrf": csrf_of(client.get(sheet_path).text)})
    return table_path, sheet_path


def test_channel_bind_uses_table(tmp_path):
    signing, public_key = make_keys()
    app = app_factory(tmp_path, public_key=public_key)
    with TestClient(app) as client:
        gm, player, _sheet_a, table_a, _invite = approve_sheet(
            client, app, player_discord="111222333444555666", table_name="Taverna"
        )
        table_b, _sheet_b = second_sheet(client, app, gm, player, table_name="Porto", sheet_name="Nara")
        table_a_id = table_a.rsplit("/", 1)[-1]
        outsider = make_user(app, "Fora", "999000111222333444")

        many = signed_post(
            client,
            signing,
            {
                "type": 2,
                "data": {"name": "ficha", "options": []},
                "member": {"user": {"id": "111222333444555666"}},
            },
        )
        assert "várias fichas" in many.json()["data"]["content"].casefold()

        dm = signed_post(
            client,
            signing,
            {
                "type": 2,
                "data": mesa_command("vincular", [{"name": "mesa", "value": table_a_id}]),
                "user": {"id": "111222333444555666"},
            },
        )
        assert "canal do servidor" in dm.json()["data"]["content"].casefold()

        refused = signed_post(
            client,
            signing,
            guild_payload(
                {
                    "type": 2,
                    "data": mesa_command("vincular", [{"name": "mesa", "value": table_a_id}]),
                    "member": {"user": {"id": outsider["discord_id"]}},
                },
                channel_id="chan-taverna",
            ),
        )
        assert "não está" in refused.json()["data"]["content"].casefold()

        bound = signed_post(
            client,
            signing,
            guild_payload(
                {
                    "type": 2,
                    "data": mesa_command("vincular", [{"name": "mesa", "value": table_a_id}]),
                    "member": {"user": {"id": "111222333444555666"}},
                },
                channel_id="chan-taverna",
                name="taverna",
            ),
        )
        assert bound.status_code == 200
        assert "Taverna" in bound.json()["data"]["content"]

        seen = signed_post(
            client,
            signing,
            guild_payload(
                {
                    "type": 2,
                    "data": mesa_command("ver"),
                    "member": {"user": {"id": "000"}},
                },
                channel_id="chan-taverna",
            ),
        )
        assert "Taverna" in seen.json()["data"]["content"]

        ficha = signed_post(
            client,
            signing,
            guild_payload(
                {
                    "type": 2,
                    "data": {"name": "ficha", "options": []},
                    "member": {"user": {"id": "111222333444555666"}},
                },
                channel_id="chan-taverna",
            ),
        )
        embed = ficha.json()["data"]["embeds"][0]
        assert embed["title"] == "Lia"
        assert embed["footer"]["text"] == "Taverna"

        thread = signed_post(
            client,
            signing,
            guild_payload(
                {
                    "type": 2,
                    "data": {"name": "ficha", "options": []},
                    "member": {"user": {"id": "111222333444555666"}},
                },
                channel_id="thread-1",
                name="combate",
                type=11,
                parent_id="chan-taverna",
            ),
        )
        assert thread.json()["data"]["embeds"][0]["title"] == "Lia"

        sign_in(client, app, gm["id"])
        page = client.get(table_a)
        assert "#taverna" in page.text
        other = client.get(table_b)
        assert "Nenhum canal ligado" in other.text

        stolen = signed_post(
            client,
            signing,
            guild_payload(
                {
                    "type": 2,
                    "data": mesa_command("vincular", [{"name": "mesa", "value": "Porto"}]),
                    "member": {"user": {"id": "111222333444555666"}},
                },
                channel_id="chan-taverna",
            ),
        )
        assert "já está ligado" in stolen.json()["data"]["content"].casefold()

        gone = signed_post(
            client,
            signing,
            guild_payload(
                {
                    "type": 2,
                    "data": mesa_command("desvincular"),
                    "member": {"user": {"id": "111222333444555666"}},
                },
                channel_id="chan-taverna",
            ),
        )
        assert "desligado" in gone.json()["data"]["content"].casefold()

        again = signed_post(
            client,
            signing,
            {
                "type": 2,
                "data": {"name": "ficha", "options": []},
                "member": {"user": {"id": "111222333444555666"}},
            },
        )
        assert "várias fichas" in again.json()["data"]["content"].casefold()


def test_mesa_vincular_autocomplete(tmp_path):
    signing, public_key = make_keys()
    app = app_factory(tmp_path, public_key=public_key)
    with TestClient(app) as client:
        gm, player, _sheet, table_path, _invite = approve_sheet(
            client, app, gm_discord="gm-auto", player_discord="111222333444555666", table_name="Taverna"
        )
        table_id = table_path.rsplit("/", 1)[-1]
        choices = signed_post(
            client,
            signing,
            {
                "type": 4,
                "data": {
                    "name": "mesa",
                    "options": [
                        {
                            "type": 1,
                            "name": "vincular",
                            "options": [{"name": "mesa", "value": "tav", "focused": True}],
                        }
                    ],
                },
                "member": {"user": {"id": gm["discord_id"]}},
            },
        )
        assert choices.json() == {
            "type": 8,
            "data": {"choices": [{"name": "Taverna", "value": table_id}]},
        }
        player_choices = signed_post(
            client,
            signing,
            {
                "type": 4,
                "data": {
                    "name": "ficha",
                    "options": [{"name": "mesa", "value": "tav", "focused": True}],
                },
                "member": {"user": {"id": "111222333444555666"}},
            },
        )
        assert player_choices.json()["data"]["choices"] == [{"name": "Taverna", "value": "Taverna"}]


def test_pedir_and_pedido_commands(tmp_path, monkeypatch):
    sent = []

    async def fake(url, payload):
        sent.append((url, payload))

    monkeypatch.setattr("mesas.app.discord_hook.post_webhook", fake)
    signing, public_key = make_keys()
    app = app_factory(tmp_path, public_key=public_key)
    with TestClient(app) as client:
        gm, player, sheet_path, table_path, invite = approve_sheet(
            client, app, gm_discord="gm-pedir", player_discord="111222333444555666"
        )
        sign_in(client, app, gm["id"])
        client.post(
            f"{table_path}/config",
            data={
                "csrf": csrf_of(client.get(table_path).text),
                "name": "Taverna",
                "webhook_url": "https://discord.com/api/webhooks/1/token",
            },
        )
        other = make_user(app, "Nox", "999888777666555444")
        sign_in(client, app, other["id"])
        client.post(f"/convite/{invite}", data={"csrf": csrf_of(client.get(f"/convite/{invite}").text)})

        player_ask = signed_post(
            client,
            signing,
            {
                "type": 2,
                "data": {
                    "name": "pedir",
                    "options": [
                        {"name": "ficha", "value": "Lia"},
                        {"name": "tipo", "value": "atributo"},
                        {"name": "alvo", "value": "FOR"},
                    ],
                },
                "member": {"user": {"id": "111222333444555666"}},
            },
        )
        assert "mestre" in player_ask.json()["data"]["content"].casefold()

        asked = signed_post(
            client,
            signing,
            {
                "type": 2,
                "data": {
                    "name": "pedir",
                    "options": [
                        {"name": "ficha", "value": "Lia"},
                        {"name": "tipo", "value": "atributo"},
                        {"name": "alvo", "value": "FOR"},
                    ],
                },
                "member": {"user": {"id": "gm-pedir"}},
            },
        )
        assert asked.status_code == 200
        body = asked.json()
        assert "flags" not in body["data"]
        assert "<@111222333444555666>" in body["data"]["content"]
        assert "Mestre pediu Força para Lia" in body["data"]["embeds"][0]["description"]
        assert sent and sent[-1][1]["embeds"][0]["title"].startswith("Pedido")

        stolen = signed_post(
            client,
            signing,
            {
                "type": 2,
                "data": {"name": "pedido", "options": []},
                "member": {"user": {"id": "999888777666555444"}},
            },
        )
        assert "nenhuma ficha" in stolen.json()["data"]["content"].casefold() or "vincul" in stolen.json()["data"]["content"].casefold()

        gm_try = signed_post(
            client,
            signing,
            {
                "type": 2,
                "data": {"name": "pedido", "options": []},
                "member": {"user": {"id": "gm-pedir"}},
            },
        )
        assert "nenhuma ficha" in gm_try.json()["data"]["content"].casefold() or "não pediu" in gm_try.json()["data"]["content"].casefold() or "vincul" in gm_try.json()["data"]["content"].casefold()

        app.state.rng = Seq([15])
        rolled = signed_post(
            client,
            signing,
            {
                "type": 2,
                "data": {"name": "pedido", "options": []},
                "member": {"user": {"id": "111222333444555666"}},
            },
        )
        assert "= 17" in rolled.json()["data"]["embeds"][0]["description"]

        again = signed_post(
            client,
            signing,
            {
                "type": 2,
                "data": {"name": "pedido", "options": []},
                "member": {"user": {"id": "111222333444555666"}},
            },
        )
        assert "não pediu" in again.json()["data"]["content"].casefold()

        sign_in(client, app, player["id"])
        assert "Pedido do mestre" not in client.get(sheet_path).text
