import re
import time
from base64 import b64decode
from urllib.parse import urlencode

from fastapi.testclient import TestClient

from mesas.app import db, security
from mesas.app.main import DiscordConfig, create_app
from mesas.app.rules import NODES, SKILLS

PNG = b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)
WEBHOOK = "https://discord.com/api/webhooks/999/super-secret-token"


def app_factory(tmp_path):
    return create_app(
        db_path=tmp_path / "t.db",
        session_secret="test-secret",
        discord=DiscordConfig(),
    )


def sign_in(client, app, user_id: int) -> None:
    conn = db.connect(app.state.db_path)
    try:
        token = db.create_session(conn, user_id)
    finally:
        conn.close()
    client.cookies.clear()
    client.cookies.set("mesas_session", security.seal(token, app.state.session_secret))


def make_user(app, name: str, discord_id: str) -> dict:
    conn = db.connect(app.state.db_path)
    try:
        return db.upsert_discord_user(conn, discord_id, name, None)
    finally:
        conn.close()


def csrf_of(html: str) -> str:
    match = re.search(r'name="csrf" value="([^"]+)"', html)
    assert match, html[:500]
    return match.group(1)


def sheet_fields(csrf: str, **extra) -> list[tuple[str, str]]:
    duelista = next(node["id"] for node in NODES.values() if node["name"] == "Duelista" and node["is_root"])
    fields = [
        ("csrf", csrf),
        ("name", "Lia"),
        ("concept", "anda leve"),
        ("level", "1"),
        ("general", "sobrevivente"),
        ("armor_tier", "nenhuma"),
        ("armor_bonus", "0"),
        ("nodes", duelista),
    ]
    attrs = {name: "0" for name in ("FOR", "DES", "CON", "INT", "SAB", "CAR")}
    extra_nodes = extra.pop("nodes", None)
    for key, value in extra.items():
        if key.startswith("attr_"):
            attrs[key.removeprefix("attr_")] = str(value)
        else:
            fields.append((key, str(value)))
    for name, value in attrs.items():
        fields.append((f"attr_{name}", value))
    if extra_nodes:
        fields = [item for item in fields if item[0] != "nodes"]
        for node_id in extra_nodes:
            fields.append(("nodes", node_id))
    return fields


def post_form(client, url: str, fields: list[tuple[str, str]]):
    return client.post(
        url,
        content=urlencode(fields),
        headers={"content-type": "application/x-www-form-urlencoded"},
    )


class Seq:
    def __init__(self, values):
        self.values = list(values)

    def randint(self, start, end):
        value = self.values.pop(0)
        assert start <= value <= end
        return value


def test_home_and_discord_config(tmp_path):
    app = app_factory(tmp_path)
    with TestClient(app) as client:
        page = client.get("/")
        assert page.status_code == 200
        assert "Entrar com Discord" in page.text
        missing = client.get("/auth/discord")
        assert missing.status_code == 503
        assert "DISCORD_CLIENT_ID" in missing.text


def test_theme_libraries_load_on_demand(tmp_path):
    app = app_factory(tmp_path)
    with TestClient(app) as client:
        page = client.get("/")
        html = page.text
        assert "/static/themes/boot.js" in html
        assert "mako.min.css" not in html.split("<noscript>")[0]
        assert "pico.min.css" not in html
        assert "bootstrap.min.css" not in html
        assert "nes.min.css" not in html
        assert "water/" not in html
        boot = client.get("/static/themes/boot.js")
        assert boot.status_code == 200
        assert "pico-light" in boot.text
        assert client.get("/static/themes/pico/pico.min.css").status_code == 200
        assert client.get("/static/themes/bootstrap/bootstrap.min.css").status_code == 200
        assert client.get("/static/themes/nes/nes.min.css").status_code == 200
        assert client.get("/static/themes/win98/98.css").status_code == 200
        assert client.get("/static/themes/water/dark.min.css").status_code == 200


def test_private_public_and_other_table(tmp_path):
    app = app_factory(tmp_path)
    with TestClient(app) as client:
        gm = make_user(app, "Mestre", "gm")
        player = make_user(app, "Lia", "lia")
        outsider = make_user(app, "Fora", "fora")
        sign_in(client, app, gm["id"])
        created = client.post("/mesas", data={"csrf": csrf_of(client.get("/mesas/nova").text), "name": "Taverna"})
        assert created.status_code == 200
        assert "Taverna" in created.text
        assert "Nenhum canal ligado" in created.text
        table_path = created.url.path
        invite = re.search(r"/convite/([A-Za-z0-9_\-]+)", created.text)
        assert invite

        sign_in(client, app, player["id"])
        joined = client.post(
            f"/convite/{invite.group(1)}",
            data={"csrf": csrf_of(client.get(f"/convite/{invite.group(1)}").text)},
        )
        assert joined.status_code == 200
        editor = client.get(f"{table_path}/fichas/nova")
        assert 'id="client-errors"' in editor.text
        assert 'class="skill-node' in editor.text
        assert 'role="tablist"' in editor.text
        assert 'role="tabpanel"' in editor.text
        assert 'id="attr-meter"' in editor.text
        assert 'data-min="5" data-max="6" data-for="4"' in editor.text
        assert '"name": "Duelista"' in editor.text
        made = post_form(
            client,
            f"{table_path}/fichas",
            sheet_fields(csrf_of(editor.text)),
        )
        assert "Aguardando o mestre" in made.text
        assert 'name="roll"' not in made.text
        sheet_path = made.url.path

        sign_in(client, app, outsider["id"])
        assert client.get(sheet_path).status_code == 404
        assert client.get(table_path).status_code == 404

        sign_in(client, app, gm["id"])
        approved = client.post(f"{sheet_path}/aprovar", data={"csrf": csrf_of(client.get(sheet_path).text)})
        assert "Proposta aceita." in approved.text
        published = client.post(
            f"{sheet_path}/publica",
            data={"csrf": csrf_of(approved.text), "public": "1"},
        )
        assert "A mesa pode ver esta ficha." in published.text

        sign_in(client, app, player["id"])
        visible = client.get(sheet_path)
        assert 'name="roll"' in visible.text
        assert 'data-ability="general:sobrevivente"' in visible.text
        assert 'data-usable="0"' in visible.text
        assert 'data-ability="node:corpo/duelista"' in visible.text
        assert 'data-usable="1"' in visible.text
        assert 'id="disc-use"' in visible.text

        other = make_user(app, "Nox", "nox")
        sign_in(client, app, other["id"])
        client.post(
            f"/convite/{invite.group(1)}",
            data={"csrf": csrf_of(client.get(f"/convite/{invite.group(1)}").text)},
        )
        seen = client.get(sheet_path)
        assert seen.status_code == 200
        assert "Aguardando" not in seen.text
        refused = client.post(f"{sheet_path}/rolar", data={"csrf": csrf_of(seen.text), "roll": "attr:FOR"})
        assert refused.status_code == 403

        sign_in(client, app, outsider["id"])
        assert client.get(sheet_path).status_code == 404


def test_skill_roll_uses_covering_root(tmp_path):
    app = app_factory(tmp_path)
    with TestClient(app) as client:
        gm = make_user(app, "Mestre", "gm-skill")
        player = make_user(app, "Lia", "lia-skill")
        sign_in(client, app, gm["id"])
        table = client.post("/mesas", data={"csrf": csrf_of(client.get("/mesas/nova").text), "name": "Arena"})
        table_path = table.url.path
        invite = re.search(r"/convite/([A-Za-z0-9_\-]+)", table.text).group(1)
        sign_in(client, app, player["id"])
        client.post(f"/convite/{invite}", data={"csrf": csrf_of(client.get(f"/convite/{invite}").text)})
        editor = client.get(f"{table_path}/fichas/nova")
        assert "Cobre:" in editor.text
        made = post_form(
            client,
            f"{table_path}/fichas",
            sheet_fields(csrf_of(editor.text), attr_FOR="3"),
        )
        sheet_path = made.url.path
        sign_in(client, app, gm["id"])
        client.post(f"{sheet_path}/aprovar", data={"csrf": csrf_of(client.get(sheet_path).text)})
        sign_in(client, app, player["id"])
        page = client.get(sheet_path)
        briga = next(skill for skill in SKILLS if skill["name"].startswith("Briga"))
        atletismo = next(skill for skill in SKILLS if skill["name"].startswith("Atletismo"))
        assert 'class="skill-prof"' in page.text
        assert "Proficiência +1" in page.text
        assert "proficiência +1" not in page.text
        assert "sem raiz" not in page.text
        app.state.rng = Seq([10])
        trained = client.post(
            f"{sheet_path}/rolar",
            data={
                "csrf": csrf_of(page.text),
                "roll": f"skill:{briga['id']}",
                "mode": "normal",
                f"attr_{briga['id']}": "FOR",
            },
        )
        assert "proficiência 1" in trained.text
        assert "= 14" in trained.text
        app.state.rng = Seq([10])
        raw = client.post(
            f"{sheet_path}/rolar",
            data={"csrf": csrf_of(client.get(sheet_path).text), "roll": f"skill:{atletismo['id']}", "mode": "normal"},
        )
        detail = raw.text.split("Lia rolou Atletismo", 1)[-1]
        assert "+ proficiência" not in detail.split("</p>", 1)[0]
        assert "= 13" in raw.text


def test_proposal_does_not_change_the_roll(tmp_path):
    app = app_factory(tmp_path)
    with TestClient(app) as client:
        gm = make_user(app, "Mestre", "gm2")
        player = make_user(app, "Lia", "lia2")
        sign_in(client, app, gm["id"])
        table = client.post("/mesas", data={"csrf": csrf_of(client.get("/mesas/nova").text), "name": "Porto"})
        table_path = table.url.path
        invite = re.search(r"/convite/([A-Za-z0-9_\-]+)", table.text).group(1)
        sign_in(client, app, player["id"])
        client.post(f"/convite/{invite}", data={"csrf": csrf_of(client.get(f"/convite/{invite}").text)})
        first = post_form(
            client,
            f"{table_path}/fichas",
            sheet_fields(csrf_of(client.get(f"{table_path}/fichas/nova").text), attr_FOR="1"),
        )
        sheet_path = first.url.path
        sign_in(client, app, gm["id"])
        client.post(f"{sheet_path}/aprovar", data={"csrf": csrf_of(client.get(sheet_path).text)})
        sign_in(client, app, player["id"])
        edited = client.get(f"{sheet_path}/editar")
        client.post(sheet_path, content=urlencode(sheet_fields(csrf_of(edited.text), attr_FOR="3")), headers={"content-type": "application/x-www-form-urlencoded"})
        app.state.rng = Seq([10])
        rolled = client.post(
            f"{sheet_path}/rolar",
            data={"csrf": csrf_of(client.get(sheet_path).text), "roll": "attr:FOR", "mode": "normal"},
        )
        assert "= 11" in rolled.text
        assert "Aguardando o mestre" in rolled.text
        app.state.rng = Seq([10])
        modal = client.post(
            f"{sheet_path}/rolar",
            data={"csrf": csrf_of(client.get(sheet_path).text), "roll": "attr:FOR", "mode": "normal"},
            headers={"accept": "application/json"},
        )
        assert modal.status_code == 200
        assert modal.json()["detail"].endswith("= 11")
        assert modal.headers["content-type"].startswith("application/json")


def test_webhook_and_background(tmp_path, monkeypatch):
    sent = []

    async def fake(url, payload):
        sent.append((url, payload))

    monkeypatch.setattr("mesas.app.discord_hook.post_webhook", fake)
    app = app_factory(tmp_path)
    with TestClient(app) as client:
        gm = make_user(app, "Mestre", "gm3")
        player = make_user(app, "Lia", "lia3")
        outsider = make_user(app, "Fora", "fora3")
        sign_in(client, app, gm["id"])
        table = client.post("/mesas", data={"csrf": csrf_of(client.get("/mesas/nova").text), "name": "Cais"})
        table_path = table.url.path
        bad = client.post(
            f"{table_path}/config",
            data={"csrf": csrf_of(table.text), "name": "Cais", "webhook_url": "https://evil.example/api/webhooks/1"},
        )
        assert "discord.com/api/webhooks" in bad.text
        assert "evil.example" not in bad.text
        saved = client.post(
            f"{table_path}/config",
            data={"csrf": csrf_of(bad.text), "name": "Cais", "webhook_url": WEBHOOK},
            files={"background": ("cena.png", PNG, "image/png")},
        )
        assert WEBHOOK in saved.text
        assert "has-scene" in saved.text
        first_bg = re.search(r"/mesas/\d+/fundo\?v=(\d+)", saved.text)
        assert first_bg
        invite = re.search(r"/convite/([A-Za-z0-9_\-]+)", saved.text).group(1)

        sign_in(client, app, player["id"])
        client.post(f"/convite/{invite}", data={"csrf": csrf_of(client.get(f"/convite/{invite}").text)})
        hidden = client.get(table_path)
        assert WEBHOOK not in hidden.text
        assert client.get(f"{table_path}/fundo").status_code == 200
        made = post_form(
            client,
            f"{table_path}/fichas",
            sheet_fields(csrf_of(client.get(f"{table_path}/fichas/nova").text)),
        )
        assert "has-scene" in made.text
        assert f"{table_path}/fundo?v=" in made.text

        sign_in(client, app, gm["id"])
        time.sleep(1.1)
        other_png = (
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
            b"\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0\x00\x00\x00\x03\x00\x01\x00\x05\xfe\xd4\xef\x00\x00\x00\x00IEND\xaeB`\x82"
        )
        replaced = client.post(
            f"{table_path}/config",
            data={"csrf": csrf_of(client.get(table_path).text), "name": "Cais", "webhook_url": WEBHOOK},
            files={"background": ("outra.png", other_png, "image/png")},
        )
        second_bg = re.search(r"/mesas/\d+/fundo\?v=(\d+)", replaced.text)
        assert second_bg
        assert second_bg.group(1) != first_bg.group(1)

        sign_in(client, app, gm["id"])
        client.post(f"{made.url.path}/aprovar", data={"csrf": csrf_of(client.get(made.url.path).text)})
        sign_in(client, app, player["id"])
        app.state.rng = Seq([12])
        rolled = client.post(
            f"{made.url.path}/rolar",
            data={"csrf": csrf_of(client.get(made.url.path).text), "roll": "attr:FOR", "mode": "normal"},
        )
        assert sent and sent[0][0] == WEBHOOK
        assert "Cais" in sent[0][1]["embeds"][0]["title"]
        assert "= 12" in sent[0][1]["embeds"][0]["description"]
        assert "Enviado ao Discord." in rolled.text

        async def boom(url, payload):
            raise RuntimeError("nope")

        monkeypatch.setattr("mesas.app.discord_hook.post_webhook", boom)
        app.state.rng = Seq([8])
        failed = client.post(
            f"{made.url.path}/rolar",
            data={"csrf": csrf_of(client.get(made.url.path).text), "roll": "attr:FOR", "mode": "normal"},
        )
        assert "= 8" in failed.text
        assert "não recebeu" in failed.text

        sign_in(client, app, outsider["id"])
        assert client.get(f"{table_path}/fundo").status_code == 404


def test_csrf_blocks_table_creation(tmp_path):
    app = app_factory(tmp_path)
    with TestClient(app) as client:
        user = make_user(app, "Mestre", "gm4")
        sign_in(client, app, user["id"])
        blocked = client.post("/mesas", data={"csrf": "nao", "name": "Fantasma"})
        assert blocked.status_code == 403
        home = client.get("/")
        assert "Fantasma" not in home.text


def test_hp_gm_direct_player_needs_approval(tmp_path):
    app = app_factory(tmp_path)
    with TestClient(app) as client:
        gm = make_user(app, "Mestre", "gm-hp")
        player = make_user(app, "Lia", "lia-hp")
        sign_in(client, app, gm["id"])
        table = client.post("/mesas", data={"csrf": csrf_of(client.get("/mesas/nova").text), "name": "Arena"})
        table_path = table.url.path
        invite = re.search(r"/convite/([A-Za-z0-9_\-]+)", table.text).group(1)
        sign_in(client, app, player["id"])
        client.post(f"/convite/{invite}", data={"csrf": csrf_of(client.get(f"/convite/{invite}").text)})
        made = post_form(
            client,
            f"{table_path}/fichas",
            sheet_fields(csrf_of(client.get(f"{table_path}/fichas/nova").text)),
        )
        sheet_path = made.url.path
        sign_in(client, app, gm["id"])
        client.post(f"{sheet_path}/aprovar", data={"csrf": csrf_of(client.get(sheet_path).text)})

        page = client.get(sheet_path)
        assert "Pedido vai para o mestre" not in page.text
        assert 'name="value"' in page.text
        assert "Aplicar PV" in page.text
        assert "Aplicar PM" in page.text
        hurt = client.post(f"{sheet_path}/vida", data={"csrf": csrf_of(page.text), "value": "7"})
        assert "Vida:" in hurt.text
        assert "Pedido de vida" not in hurt.text
        assert "7/" in hurt.text

        sign_in(client, app, player["id"])
        page = client.get(sheet_path)
        assert "Sua mudança precisa do aceite do mestre." in page.text
        asked = client.post(f"{sheet_path}/vida", data={"csrf": csrf_of(page.text), "value": "5"})
        assert "enviado ao mestre" in asked.text
        assert "Aguardando o mestre." in asked.text

        sign_in(client, app, gm["id"])
        review = client.get(sheet_path)
        assert "Pedido de vida:" in review.text
        accepted = client.post(
            f"{sheet_path}/vida/aprovar",
            data={"csrf": csrf_of(review.text)},
        )
        assert "Vida aceita:" in accepted.text
        assert "Pedido de vida:" not in accepted.text


def test_pm_gm_direct_player_needs_approval(tmp_path):
    app = app_factory(tmp_path)
    with TestClient(app) as client:
        gm = make_user(app, "Mestre", "gm-pm")
        player = make_user(app, "Lia", "lia-pm")
        sign_in(client, app, gm["id"])
        table = client.post("/mesas", data={"csrf": csrf_of(client.get("/mesas/nova").text), "name": "Fonte"})
        table_path = table.url.path
        invite = re.search(r"/convite/([A-Za-z0-9_\-]+)", table.text).group(1)
        sign_in(client, app, player["id"])
        client.post(f"/convite/{invite}", data={"csrf": csrf_of(client.get(f"/convite/{invite}").text)})
        made = post_form(
            client,
            f"{table_path}/fichas",
            sheet_fields(csrf_of(client.get(f"{table_path}/fichas/nova").text), attr_INT=2),
        )
        sheet_path = made.url.path
        sign_in(client, app, gm["id"])
        client.post(f"{sheet_path}/aprovar", data={"csrf": csrf_of(client.get(sheet_path).text)})

        page = client.get(sheet_path)
        spent = client.post(f"{sheet_path}/pm", data={"csrf": csrf_of(page.text), "value": "2"})
        assert "PM:" in spent.text
        assert "Pedido de PM" not in spent.text
        assert "2/6" in spent.text

        sign_in(client, app, player["id"])
        page = client.get(sheet_path)
        asked = client.post(f"{sheet_path}/pm", data={"csrf": csrf_of(page.text), "value": "1"})
        assert "enviado ao mestre" in asked.text
        assert "Pedido de PM:" in asked.text

        sign_in(client, app, gm["id"])
        review = client.get(sheet_path)
        assert "Pedido de PM:" in review.text
        accepted = client.post(
            f"{sheet_path}/pm/aprovar",
            data={"csrf": csrf_of(review.text)},
        )
        assert "PM aceito:" in accepted.text
        assert "Pedido de PM:" not in accepted.text
        assert "1/6" in accepted.text


def test_gm_requests_roll_only_owner_fulfills(tmp_path, monkeypatch):
    sent = []

    async def fake(url, payload):
        sent.append((url, payload))

    monkeypatch.setattr("mesas.app.discord_hook.post_webhook", fake)
    app = app_factory(tmp_path)
    with TestClient(app) as client:
        gm = make_user(app, "Mestre", "gm-req")
        player = make_user(app, "Lia", "lia-req")
        other = make_user(app, "Nox", "nox-req")
        sign_in(client, app, gm["id"])
        table = client.post("/mesas", data={"csrf": csrf_of(client.get("/mesas/nova").text), "name": "Porto"})
        table_path = table.url.path
        client.post(
            f"{table_path}/config",
            data={"csrf": csrf_of(table.text), "name": "Porto", "webhook_url": WEBHOOK},
        )
        invite = re.search(r"/convite/([A-Za-z0-9_\-]+)", client.get(table_path).text).group(1)

        gm_sheet = post_form(
            client,
            f"{table_path}/fichas",
            sheet_fields(csrf_of(client.get(f"{table_path}/fichas/nova").text), name="NPC"),
        )
        gm_page = client.get(gm_sheet.url.path)
        assert "Pedir dado" not in gm_page.text
        blocked = client.post(
            f"{gm_sheet.url.path}/pedir",
            data={"csrf": csrf_of(gm_page.text), "roll": "attr:FOR", "mode": "normal"},
        )
        assert blocked.status_code == 403

        sign_in(client, app, player["id"])
        client.post(f"/convite/{invite}", data={"csrf": csrf_of(client.get(f"/convite/{invite}").text)})
        made = post_form(
            client,
            f"{table_path}/fichas",
            sheet_fields(csrf_of(client.get(f"{table_path}/fichas/nova").text), attr_FOR="2"),
        )
        sheet_path = made.url.path
        waiting = client.get(sheet_path)
        sign_in(client, app, gm["id"])
        early = client.post(
            f"{sheet_path}/pedir",
            data={"csrf": csrf_of(client.get(sheet_path).text), "roll": "attr:FOR", "mode": "normal"},
        )
        assert early.status_code == 403
        client.post(f"{sheet_path}/aprovar", data={"csrf": csrf_of(client.get(sheet_path).text)})
        client.post(
            f"{sheet_path}/publica",
            data={"csrf": csrf_of(client.get(sheet_path).text), "public": "1"},
        )
        gm_view = client.get(sheet_path)
        assert "Pedir dado" in gm_view.text
        asked = client.post(
            f"{sheet_path}/pedir",
            data={"csrf": csrf_of(gm_view.text), "roll": "attr:FOR", "mode": "vantagem"},
        )
        assert "Pedido enviado" in asked.text
        assert "Pedido do mestre" in asked.text
        assert "Esperando Lia" in asked.text
        assert sent and sent[0][0] == WEBHOOK
        assert sent[0][1]["embeds"][0]["title"].startswith("Pedido")
        assert "<@lia-req>" in sent[0][1]["content"]
        request_id = re.search(r"/pedidos/(\d+)/cancelar", asked.text).group(1)

        stolen = client.post(f"/pedidos/{request_id}/rolar", data={"csrf": csrf_of(asked.text)})
        assert stolen.status_code == 403

        sign_in(client, app, other["id"])
        client.post(f"/convite/{invite}", data={"csrf": csrf_of(client.get(f"/convite/{invite}").text)})
        other_table = client.get(table_path)
        assert "Pedidos de dado" in other_table.text
        assert "Rolar" not in other_table.text
        refused = client.post(
            f"/pedidos/{request_id}/rolar",
            data={"csrf": csrf_of(other_table.text)},
        )
        assert refused.status_code == 403

        sign_in(client, app, player["id"])
        home = client.get("/")
        assert "Pedido do mestre" in home.text
        mesa = client.get(table_path)
        assert "Força (vantagem)" in mesa.text
        assert 'action="/pedidos/' in mesa.text
        app.state.rng = Seq([4, 18])
        rolled = client.post(
            f"/pedidos/{request_id}/rolar",
            data={"csrf": csrf_of(mesa.text)},
        )
        assert "Lia rolou Força" in rolled.text
        assert "vantagem" in rolled.text
        assert "= 20" in rolled.text
        assert "Pedido do mestre" not in rolled.text
        again = client.post(
            f"/pedidos/{request_id}/rolar",
            data={"csrf": csrf_of(client.get(sheet_path).text)},
        )
        assert again.status_code == 404
        assert "Pedido do mestre" not in client.get("/").text


def test_sheet_notes_render_markdown_and_editor(tmp_path):
    app = app_factory(tmp_path)
    with TestClient(app) as client:
        gm = make_user(app, "Mestre", "gm-notes")
        sign_in(client, app, gm["id"])
        table = client.post("/mesas", data={"csrf": csrf_of(client.get("/mesas/nova").text), "name": "Notas"})
        table_path = table.url.path
        notes = "**Forte**\n\n- um\n- dois\n\n<script>alert(1)</script>\n\n[ruim](javascript:alert(1))"
        made = post_form(
            client,
            f"{table_path}/fichas",
            sheet_fields(csrf_of(client.get(f"{table_path}/fichas/nova").text), notes=notes),
        )
        page = client.get(made.url.path)
        assert page.status_code == 200
        assert "<strong>Forte</strong>" in page.text
        assert "<li>um</li>" in page.text
        assert "<script>alert(1)</script>" not in page.text
        assert "javascript:" not in page.text
        assert "Mostrar mais" in page.text
        editor = client.get(f"{made.url.path}/editar")
        assert editor.status_code == 200
        assert 'data-notes-toolbar' in editor.text
        assert 'id="notes-editor"' in editor.text
        assert "<strong>Forte</strong>" in editor.text


def test_use_elo_heals_chosen_sheet(tmp_path):
    app = app_factory(tmp_path)
    with TestClient(app) as client:
        gm = make_user(app, "Mestre", "gm-elo")
        healer = make_user(app, "Lia", "lia-elo")
        ally = make_user(app, "Nox", "nox-elo")
        sign_in(client, app, gm["id"])
        table = client.post("/mesas", data={"csrf": csrf_of(client.get("/mesas/nova").text), "name": "Cura"})
        table_path = table.url.path
        invite = re.search(r"/convite/([A-Za-z0-9_\-]+)", table.text).group(1)

        sign_in(client, app, healer["id"])
        client.post(f"/convite/{invite}", data={"csrf": csrf_of(client.get(f"/convite/{invite}").text)})
        elo = next(node["id"] for node in NODES.values() if node["name"] == "Elo" and node["is_root"])
        healer_fields = [
            ("name", "Lia") if key == "name" else (key, value)
            for key, value in sheet_fields(
                csrf_of(client.get(f"{table_path}/fichas/nova").text),
                nodes=[elo],
                attr_CAR="3",
                attr_INT="2",
            )
        ]
        made = post_form(client, f"{table_path}/fichas", healer_fields)
        healer_path = made.url.path

        sign_in(client, app, ally["id"])
        client.post(f"/convite/{invite}", data={"csrf": csrf_of(client.get(f"/convite/{invite}").text)})
        ally_fields = [
            ("name", "Nox") if key == "name" else (key, value)
            for key, value in sheet_fields(csrf_of(client.get(f"{table_path}/fichas/nova").text))
        ]
        ally_made = post_form(client, f"{table_path}/fichas", ally_fields)
        ally_path = ally_made.url.path
        ally_id = int(ally_path.rsplit("/", 1)[-1])

        sign_in(client, app, gm["id"])
        client.post(f"{healer_path}/aprovar", data={"csrf": csrf_of(client.get(healer_path).text)})
        client.post(f"{ally_path}/aprovar", data={"csrf": csrf_of(client.get(ally_path).text)})
        client.post(f"{ally_path}/vida", data={"csrf": csrf_of(client.get(ally_path).text), "value": "2"})

        sign_in(client, app, healer["id"])
        page = client.get(healer_path)
        assert 'id="disc-use"' in page.text
        assert 'id="use-dialog"' in page.text
        assert 'data-ability="node:voz/elo"' in page.text
        assert 'data-pick="1"' in page.text
        assert "Nox" in page.text
        assert "Quem curar" in page.text or "use-targets-label" in page.text

        app.state.rng = Seq([4])
        used = client.post(
            f"{healer_path}/usar",
            data={
                "csrf": csrf_of(page.text),
                "ability": "node:voz/elo",
                "mode": "heal",
                "target": str(ally_id),
            },
            headers={"Accept": "application/json"},
        )
        assert used.status_code == 200
        body = used.json()
        assert "usou Elo" in body["summary"]
        assert "Nox" in body["summary"]
        assert body["reload"] is True

        sign_in(client, app, gm["id"])
        nox = client.get(ally_path)
        assert "9/10" in nox.text
        lia = client.get(healer_path)
        assert "5/6" in lia.text

        feed = client.get(table_path)
        assert "usou Elo" in feed.text

        sign_in(client, app, gm["id"])
        client.post(
            f"{healer_path}/publica",
            data={"csrf": csrf_of(client.get(healer_path).text), "public": "1"},
        )
        sign_in(client, app, ally["id"])
        stolen = client.post(
            f"{healer_path}/usar",
            data={"csrf": csrf_of(client.get(healer_path).text), "ability": "node:voz/elo", "target": str(ally_id)},
        )
        assert stolen.status_code == 403


def test_use_segundo_folego(tmp_path):
    app = app_factory(tmp_path)
    with TestClient(app) as client:
        gm = make_user(app, "Mestre", "gm-folego")
        player = make_user(app, "Lia", "lia-folego")
        sign_in(client, app, gm["id"])
        table = client.post("/mesas", data={"csrf": csrf_of(client.get("/mesas/nova").text), "name": "Folego"})
        table_path = table.url.path
        invite = re.search(r"/convite/([A-Za-z0-9_\-]+)", table.text).group(1)
        sign_in(client, app, player["id"])
        client.post(f"/convite/{invite}", data={"csrf": csrf_of(client.get(f"/convite/{invite}").text)})
        made = post_form(
            client,
            f"{table_path}/fichas",
            sheet_fields(
                csrf_of(client.get(f"{table_path}/fichas/nova").text),
                general="segundo-folego",
                attr_CON="2",
            ),
        )
        sheet_path = made.url.path
        sign_in(client, app, gm["id"])
        client.post(f"{sheet_path}/aprovar", data={"csrf": csrf_of(client.get(sheet_path).text)})
        page = client.get(sheet_path)
        # CON 2: PV = 8+2 = 10, sobrevivente would be +2 but general is folego
        client.post(f"{sheet_path}/vida", data={"csrf": csrf_of(page.text), "value": "4"})
        sign_in(client, app, player["id"])
        page = client.get(sheet_path)
        assert 'data-ability="general:segundo-folego"' in page.text
        assert 'data-self="1"' in page.text
        used = client.post(
            f"{sheet_path}/usar",
            data={"csrf": csrf_of(page.text), "ability": "general:segundo-folego"},
            headers={"Accept": "application/json"},
        )
        assert used.status_code == 200
        assert "Segundo Fôlego" in used.json()["summary"]
        healed = client.get(sheet_path)
        assert "7/" in healed.text
