"""Rotas das mesas, fichas e rolagens."""

from __future__ import annotations

import hmac
import json
import re
import secrets
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from mesas.app import abilities, access, db, discord_auth, discord_bot, discord_hook, notes, rolls, rules, security

router = APIRouter()
_APP_DIR = Path(__file__).parent
_STATIC = _APP_DIR / "static"
TEMPLATES = Jinja2Templates(directory=str(_APP_DIR / "templates"))
TEMPLATES.env.auto_reload = True
_FILE_NAME = re.compile(r"^\d+\.(png|jpg|gif|webp)$")
_MAX_IMAGE = 4 * 1024 * 1024


def _asset_v() -> str:
    times = [
        path.stat().st_mtime_ns
        for name in ("mesa.css", "mesa.js")
        if (path := _STATIC / name).is_file()
    ]
    return str(max(times) if times else 0)


def _short_time(value: str) -> str:
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return value
    return parsed.strftime("%d/%m %H:%M UTC")


def _signed(value) -> str:
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return f"+{value}"
    return str(value)


TEMPLATES.env.filters["short_time"] = _short_time
TEMPLATES.env.filters["signed"] = _signed
TEMPLATES.env.filters["markdown_notes"] = notes.render_notes


def render(request: Request, name: str, status_code: int = 200, **ctx):
    session = getattr(request.state, "session", None)
    flash = None
    if session is not None:
        flash = db.pop_flash(request.state.conn, session["token"])
    scene = ctx.get("scene_url")
    ctx.setdefault("user", getattr(request.state, "user", None))
    ctx.setdefault("csrf", session["csrf"] if session else "")
    ctx.setdefault("flash", flash)
    ctx.setdefault("scene_url", None)
    ctx.setdefault("body_class", "has-scene" if scene else "")
    ctx.setdefault("next_path", "/")
    ctx.setdefault("asset_v", _asset_v())
    context = {"request": request, **ctx}
    try:
        return TEMPLATES.TemplateResponse(request, name, context, status_code=status_code)
    except TypeError:
        return TEMPLATES.TemplateResponse(name, context, status_code=status_code)


async def posted(request: Request):
    if not hasattr(request.state, "_form"):
        request.state._form = await request.form()
    return request.state._form


def require_user(request: Request):
    if request.state.user:
        return None
    target = request.url.path
    if request.url.query:
        target = f"{target}?{request.url.query}"
    nxt = quote(security.safe_next(target), safe="/")
    return RedirectResponse(f"/?next={nxt}", status_code=303)


def csrf_ok(request: Request, form) -> bool:
    given = str(form.get("csrf") or "")
    expected = str(request.state.session["csrf"])
    if len(given) != len(expected):
        return False
    return hmac.compare_digest(given, expected)


def _loads(raw: str | None) -> dict | None:
    if not raw:
        return None
    return json.loads(raw)


def _blank() -> dict:
    return {
        "name": "",
        "concept": "",
        "level": 1,
        "attrs": {name: 0 for name in rules.ATTRS},
        "nodes": [],
        "general": "",
        "weapons": [],
        "armor": {"tier": "nenhuma", "bonus": 0},
        "shield": False,
        "notes": "",
    }


def _catalog_json() -> str:
    slim = [
        {
            "id": node["id"],
            "name": node["name"],
            "parent_id": node["parent_id"],
            "requires": node["requires"],
            "is_root": node["is_root"],
        }
        for node in rules.NODES.values()
    ]
    return json.dumps(slim, ensure_ascii=False).replace("<", "\\u003c")


def _budget(draft: dict) -> dict | None:
    level = draft.get("level")
    attrs = draft.get("attrs") if isinstance(draft.get("attrs"), dict) else {}
    if not isinstance(level, int) or not 1 <= level <= 20:
        return None
    if any(not isinstance(attrs.get(name), int) or isinstance(attrs.get(name), bool) for name in rules.ATTRS):
        return None
    try:
        spent = sum(rules.attr_cost(max(-10, min(10, attrs[name]))) for name in rules.ATTRS)
    except ValueError:
        return None
    known = [node_id for node_id in draft.get("nodes", []) if node_id in rules.NODES]
    roots = [node_id for node_id in known if rules.NODES[node_id]["is_root"]]
    return {
        "spent": spent,
        "budget": rules.attr_budget(level),
        "pd": max(0, len(roots) - 1) + (len(known) - len(roots)),
        "pd_budget": rules.pd_budget(level),
    }


def _open_branches(selected: list[str]) -> set[str]:
    found = set()
    for node_id in selected:
        node = rules.NODES.get(node_id)
        if node:
            found.add(f"{node['domain_id']}:{node['branch']}")
    return found


def _grouped(payload: dict) -> list[dict]:
    order = {domain["id"]: domain["name"] for domain in rules.DOMAINS}
    owned = set(payload["nodes"])
    children_of: dict[str, list[dict]] = {}
    for node in rules.NODES.values():
        parent = node.get("parent_id")
        if parent:
            children_of.setdefault(parent, []).append(node)
    groups: dict[str, dict] = {}
    ordered: list[dict] = []
    for node_id in payload["nodes"]:
        node = rules.NODES[node_id]
        bucket = groups.get(node["domain_id"])
        if bucket is None:
            bucket = {"name": order.get(node["domain_id"], node["domain_id"]), "nodes": []}
            groups[node["domain_id"]] = bucket
            ordered.append(bucket)
        forks = [
            {
                "name": child["name"],
                "detail": child.get("detail") or "",
                "owned": child["id"] in owned,
                "req_label": rules._req_label(child),
            }
            for child in sorted(children_of.get(node["id"], []), key=lambda item: item["name"])
        ]
        bucket["nodes"].append(
            {**node, "req_label": rules._req_label(node), "forks": forks, **abilities.present_node(node)}
        )
    return ordered


def _table_sheets(conn, table_id: int) -> tuple[dict[int, dict], list[dict]]:
    sheets: dict[int, dict] = {}
    targets: list[dict] = []
    for character in db.characters_of(conn, table_id):
        if not character.get("approved_json"):
            continue
        payload = json.loads(character["approved_json"])
        name = payload.get("name") or "Sem nome"
        sheets[int(character["id"])] = {
            "name": name,
            "hp": int(rules.current_hp(character, payload)),
            "hp_max": int(rules.hp_max(payload)),
        }
        targets.append({"id": int(character["id"]), "name": name})
    return sheets, targets


def _armor_label(payload: dict) -> str:
    armor = rules.ARMORS[payload["armor"]["tier"]]
    if armor["id"] == "nenhuma":
        text = "Nenhuma"
    else:
        text = f"{armor['name']} +{payload['armor']['bonus']}"
    if payload["shield"]:
        text += " · escudo"
    return text


def _resource_target(form: dict, current: int, maximum: int) -> int | None:
    raw_value = form.get("value")
    if raw_value not in (None, ""):
        try:
            return max(0, min(maximum, int(str(raw_value))))
        except ValueError:
            return None
    try:
        delta = int(str(form.get("delta") or "0"))
    except ValueError:
        return None
    if delta == 0:
        return None
    return max(0, min(maximum, current + delta))


def _card(character: dict, level: str, user_id: int) -> dict:
    if level == "approved":
        payload = json.loads(character["approved_json"])
        badges = ["Pública"]
    else:
        raw = character["approved_json"] or character["pending_json"] or character["draft_json"]
        payload = json.loads(raw) if raw else {"name": "Sem nome"}
        badges = []
        if character["approved_json"]:
            badges.append("Na mesa")
        if character["pending_json"]:
            badges.append("Proposta")
        elif character["draft_json"] and not character["approved_json"]:
            badges.append("Recusada")
        if character.get("pending_hp") is not None:
            badges.append("PV")
        if character.get("pending_pm") is not None:
            badges.append("PM")
        if character["is_public"] and character["approved_json"]:
            badges.append("Pública")
    if rules.is_monster(payload):
        badges.insert(0, "Monstro")
    return {
        "id": character["id"],
        "name": payload.get("name") or "Sem nome",
        "owner_name": character["owner_name"],
        "badges": badges,
        "mine": character["owner_user_id"] == user_id,
    }


def _member_table(request: Request, table_id: int):
    user = request.state.user
    table = db.get_table(request.state.conn, table_id) if user else None
    member = db.membership(request.state.conn, table_id, user["id"]) if user and table else None
    if not table or not member:
        return None
    return table, member


def _play(request: Request, character_id: int):
    user = request.state.user
    if not user:
        return None
    character = db.get_character(request.state.conn, character_id)
    if not character:
        return None
    table = db.get_table(request.state.conn, character["table_id"])
    member = db.membership(request.state.conn, character["table_id"], user["id"])
    if not table or access.view_level(user["id"], member, character) == "none":
        return None
    return character, table, member


def _sheet_name(character: dict) -> str:
    raw = character.get("approved_json")
    if not raw:
        return "Sem nome"
    try:
        return json.loads(raw).get("name") or "Sem nome"
    except json.JSONDecodeError:
        return "Sem nome"


def _request_card(row: dict, user_id: int) -> dict:
    mode = row["mode"]
    label = row["label"] if mode == "normal" else f"{row['label']} ({mode})"
    name = _sheet_name(row)
    return {
        "id": row["id"],
        "character_id": row["character_id"],
        "character_name": name,
        "owner_name": row.get("owner_name") or "",
        "label": label,
        "table_name": row.get("table_name") or "",
        "mine": int(row["owner_user_id"]) == int(user_id),
        "when": row["created_at"],
    }


def _spec_from_form(form, payload: dict) -> dict:
    raw = str(form.get("roll") or "")
    mode = str(form.get("mode") or "normal")
    if rules.is_monster(payload):
        raise ValueError("Monstro não recebe pedido de dado.")
    if raw.startswith("attr:"):
        attribute = raw.split(":", 1)[1]
        return rolls.check_spec(payload, kind="attr", key=attribute, attribute=attribute, mode=mode)
    if raw.startswith("skill:"):
        skill_id = raw.split(":", 1)[1]
        skill = rules.SKILL_BY_ID.get(skill_id)
        if skill is None:
            raise ValueError("Perícia inválida.")
        attribute = skill["attributes"][0] if len(skill["attributes"]) == 1 else str(form.get(f"attr_{skill_id}") or "")
        return rolls.check_spec(payload, kind="skill", key=skill_id, attribute=attribute, mode=mode)
    raise ValueError("Escolha o que pedir.")


async def _announce_request(table: dict, character: dict, spec: dict) -> str:
    summary, detail = rolls.describe_request(_sheet_name(character), spec)
    if not table.get("webhook_url"):
        return "off"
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
        return "ok"
    except Exception:
        return "fail"


async def _publish_roll(conn, table: dict, character: dict, user_id: int, payload: dict, result: dict) -> tuple[int, str, str, str]:
    summary, detail = rolls.describe(payload["name"], result)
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
    return roll_id, summary, detail, status


def sniff_image(data: bytes) -> str | None:
    if len(data) < 12 or len(data) > _MAX_IMAGE:
        return None
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "gif"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "webp"
    return None


def save_background(folder: Path, table_id: int, data: bytes, kind: str) -> str:
    ext = {"png": ".png", "jpeg": ".jpg", "gif": ".gif", "webp": ".webp"}[kind]
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob(f"{table_id}.*"):
        old.unlink()
    name = f"{table_id}{ext}"
    (folder / name).write_bytes(data)
    return name


def clear_background(folder: Path, table_id: int) -> None:
    for old in folder.glob(f"{table_id}.*"):
        old.unlink()


def _scene_url(request: Request, table: dict | None) -> str | None:
    if not table or not table.get("background_file"):
        return None
    name = str(table["background_file"])
    root: Path = request.app.state.backgrounds.resolve()
    path = (root / name).resolve()
    version = 0
    if _FILE_NAME.fullmatch(name) and path.parent == root and path.is_file():
        version = int(path.stat().st_mtime)
    return f"/mesas/{table['id']}/fundo?v={version}"


def _form_context(draft: dict, *, table: dict, action: str, is_gm: bool, errors: list[str], heading: str) -> dict:
    selected = [node_id for node_id in draft.get("nodes", []) if isinstance(node_id, str)]
    attrs = draft.get("attrs") if isinstance(draft.get("attrs"), dict) else {}
    return {
        "draft": draft,
        "selected": selected,
        "locked": rules.locked_ids(selected, attrs),
        "open_branches": _open_branches(selected),
        "domains": rules.present_domains(),
        "generals": list(rules.GENERALS.values()),
        "weapons": list(rules.WEAPONS.values()),
        "armors": list(rules.ARMORS.values()),
        "attributes": rules.ATTRS,
        "attr_names": rules.ATTR_NAMES,
        "node_catalog": _catalog_json(),
        "budget": _budget(draft),
        "errors": errors,
        "is_gm": is_gm,
        "table": table,
        "action": action,
        "heading": heading,
    }


def _csrf_fail(request: Request):
    return render(
        request,
        "erro.html",
        status_code=403,
        title="Não deu",
        message="Essa ação expirou. Recarregue a página.",
    )


async def _store(request: Request, form, *, table: dict, member: dict, character: dict | None):
    draft = rules.payload_from_form(form)
    is_gm = member["role"] == "gm"
    action = f"/fichas/{character['id']}" if character else f"/mesas/{table['id']}/fichas"
    heading = "Editar ficha" if character else "Nova ficha"
    try:
        clean = rules.validate(draft)
    except rules.SheetError as exc:
        return render(
            request,
            "ficha_form.html",
            status_code=400,
            **_form_context(draft, table=table, action=action, is_gm=is_gm, errors=exc.errors, heading=heading),
        )
    text = json.dumps(clean, ensure_ascii=False)
    if character is None:
        character_id = db.insert_character(
            request.state.conn,
            table["id"],
            request.state.user["id"],
            text,
            approved=is_gm,
        )
    else:
        character_id = character["id"]
        if is_gm:
            db.apply_gm(request.state.conn, character_id, text)
        else:
            db.save_proposal(request.state.conn, character_id, text)
    if is_gm:
        derived = rules.derive(clean)
        db.clamp_hp(request.state.conn, character_id, derived["pv"])
        db.clamp_pm(request.state.conn, character_id, derived["pm"])
        db.set_flash(request.state.conn, request.state.session["token"], "Ficha atualizada.")
    else:
        db.set_flash(request.state.conn, request.state.session["token"], "Proposta enviada ao mestre.")
    return RedirectResponse(f"/fichas/{character_id}", status_code=303)


@router.get("/")
async def home(request: Request, next: str = "/"):
    user = request.state.user
    tables = db.tables_for_user(request.state.conn, user["id"]) if user else []
    pending = []
    if user:
        pending = [_request_card(row, user["id"]) for row in db.pending_requests_for_owner(request.state.conn, user["id"])]
    return render(
        request,
        "home.html",
        tables=tables,
        pending_requests=pending,
        next_path=security.safe_next(next),
    )


@router.post("/discord/interactions")
async def discord_interactions(request: Request):
    body = await request.body()
    signature = request.headers.get("X-Signature-Ed25519", "")
    timestamp = request.headers.get("X-Signature-Timestamp", "")
    public_key = getattr(request.app.state.discord, "public_key", "") or ""
    if not discord_bot.verify_signature(public_key, signature, timestamp, body):
        return JSONResponse({"error": "invalid request signature"}, status_code=401)
    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return JSONResponse({"error": "bad json"}, status_code=400)
    response = await discord_bot.handle_interaction(
        request.state.conn,
        payload,
        rng=request.app.state.rng,
    )
    return JSONResponse(response)


@router.get("/auth/discord")
async def discord_start(request: Request, next: str = "/"):
    cfg = request.app.state.discord
    if not (cfg.client_id and cfg.client_secret and cfg.redirect_uri):
        return render(
            request,
            "erro.html",
            status_code=503,
            title="Discord",
            message="Falta DISCORD_CLIENT_ID, DISCORD_CLIENT_SECRET e DISCORD_REDIRECT_URI no mesas/.env.",
        )
    state = secrets.token_urlsafe(24)
    db.set_oauth(request.state.conn, request.state.cookie_token, state, security.safe_next(next))
    return RedirectResponse(discord_auth.authorize_url(cfg, state), status_code=303)


@router.get("/auth/discord/callback")
async def discord_callback(request: Request, code: str = "", state: str = ""):
    session = request.state.session
    if not code or not state or state != (session["oauth_state"] or ""):
        db.set_flash(request.state.conn, session["token"], "O login expirou. Tente de novo.")
        return RedirectResponse("/", status_code=303)
    nxt = security.safe_next(session["next_url"])
    try:
        identity = await discord_auth.fetch_identity(request.app.state.discord, code)
    except Exception:
        db.set_flash(request.state.conn, session["token"], "O Discord não confirmou o login.")
        return RedirectResponse("/", status_code=303)
    username = str(identity.get("global_name") or identity.get("username") or "Jogador").strip()[:80]
    user = db.upsert_discord_user(
        request.state.conn,
        str(identity["id"]),
        username or "Jogador",
        identity.get("avatar"),
    )
    request.state.cookie_token = db.rotate_session(request.state.conn, request.state.cookie_token, user["id"])
    return RedirectResponse(nxt, status_code=303)


@router.post("/sair")
async def logout(request: Request):
    form = await posted(request)
    if not csrf_ok(request, form):
        return _csrf_fail(request)
    db.destroy_session(request.state.conn, request.state.session["token"])
    request.state.clear_cookie = True
    request.state.cookie_token = None
    return RedirectResponse("/", status_code=303)


@router.get("/mesas/nova")
async def new_table_form(request: Request):
    bounced = require_user(request)
    if bounced:
        return bounced
    return render(request, "mesa_nova.html", error="")


@router.post("/mesas")
async def create_table(request: Request):
    bounced = require_user(request)
    if bounced:
        return bounced
    form = await posted(request)
    if not csrf_ok(request, form):
        return _csrf_fail(request)
    name = str(form.get("name") or "").strip()
    if not 2 <= len(name) <= 60:
        return render(
            request,
            "mesa_nova.html",
            status_code=400,
            error="O nome da mesa precisa ter de 2 a 60 letras.",
        )
    table = db.create_table(request.state.conn, name, request.state.user["id"])
    return RedirectResponse(f"/mesas/{table['id']}", status_code=303)


@router.get("/mesas/{table_id}")
async def table_page(request: Request, table_id: int):
    bounced = require_user(request)
    if bounced:
        return bounced
    found = _member_table(request, table_id)
    if not found:
        raise HTTPException(404)
    table, member = found
    user = request.state.user
    is_gm = member["role"] == "gm"
    characters = db.characters_of(request.state.conn, table_id)
    cards = []
    queue = []
    for character in characters:
        level = access.view_level(user["id"], member, character)
        if level == "none":
            continue
        cards.append(_card(character, level, user["id"]))
        if is_gm and character["pending_json"]:
            pending = json.loads(character["pending_json"])
            queue.append(
                {
                    "id": character["id"],
                    "name": pending.get("name") or "Sem nome",
                    "owner_name": character["owner_name"],
                }
            )
        if is_gm and character.get("pending_hp") is not None and character["approved_json"]:
            approved = json.loads(character["approved_json"])
            queue.append(
                {
                    "id": character["id"],
                    "name": f"{approved.get('name') or 'Sem nome'} · PV → {character['pending_hp']}",
                    "owner_name": character["owner_name"],
                }
            )
        if is_gm and character.get("pending_pm") is not None and character["approved_json"]:
            approved = json.loads(character["approved_json"])
            queue.append(
                {
                    "id": character["id"],
                    "name": f"{approved.get('name') or 'Sem nome'} · PM → {character['pending_pm']}",
                    "owner_name": character["owner_name"],
                }
            )
    feed = [
        {
            "summary": roll["summary"],
            "detail": roll["detail"],
            "when": roll["created_at"],
            "discord_status": roll["discord_status"],
        }
        for roll in db.recent_rolls(request.state.conn, table_id)
    ]
    pending_requests = [
        _request_card(row, user["id"]) for row in db.pending_requests_for_table(request.state.conn, table_id)
    ]
    invite_url = f"{request.base_url}convite/{table['invite_code']}" if is_gm else ""
    return render(
        request,
        "mesa.html",
        table=table,
        is_gm=is_gm,
        members=db.members_of(request.state.conn, table_id),
        cards=cards,
        queue=queue,
        rolls=feed,
        pending_requests=pending_requests,
        invite_url=invite_url,
        discord_channels=db.channels_for_table(request.state.conn, table_id),
        scene_url=_scene_url(request, table),
    )


@router.post("/mesas/{table_id}/config")
async def table_config(request: Request, table_id: int):
    bounced = require_user(request)
    if bounced:
        return bounced
    found = _member_table(request, table_id)
    if not found:
        raise HTTPException(404)
    table, member = found
    if member["role"] != "gm":
        raise HTTPException(status_code=403, detail="Só o mestre mexe na mesa.")
    form = await posted(request)
    if not csrf_ok(request, form):
        return _csrf_fail(request)
    name = str(form.get("name") or "").strip()
    errors: list[str] = []
    if not 2 <= len(name) <= 60:
        errors.append("O nome da mesa precisa ter de 2 a 60 letras.")
    try:
        webhook = discord_hook.normalize_webhook(str(form.get("webhook_url") or ""))
    except ValueError as exc:
        errors.append(str(exc))
        webhook = ""
    upload = form.get("background")
    image = None
    if upload is not None and getattr(upload, "filename", ""):
        data = await upload.read()
        kind = sniff_image(data)
        if kind is None:
            errors.append("O fundo precisa ser png, jpg, gif ou webp de até 4 MB.")
        else:
            image = (data, kind)
    if errors:
        db.set_flash(request.state.conn, request.state.session["token"], " ".join(errors))
        return RedirectResponse(f"/mesas/{table_id}", status_code=303)
    folder: Path = request.app.state.backgrounds
    background = table["background_file"]
    if str(form.get("clear_background") or "") == "1":
        clear_background(folder, table_id)
        background = None
    if image is not None:
        background = save_background(folder, table_id, image[0], image[1])
    db.update_table(
        request.state.conn,
        table_id,
        name=name,
        webhook_url=webhook or None,
        background_file=background,
    )
    db.set_flash(request.state.conn, request.state.session["token"], "Mesa atualizada.")
    return RedirectResponse(f"/mesas/{table_id}", status_code=303)


@router.post("/mesas/{table_id}/convite")
async def new_invite(request: Request, table_id: int):
    bounced = require_user(request)
    if bounced:
        return bounced
    found = _member_table(request, table_id)
    if not found:
        raise HTTPException(404)
    _table, member = found
    if member["role"] != "gm":
        raise HTTPException(status_code=403, detail="Só o mestre mexe na mesa.")
    form = await posted(request)
    if not csrf_ok(request, form):
        return _csrf_fail(request)
    db.regenerate_invite(request.state.conn, table_id)
    db.set_flash(request.state.conn, request.state.session["token"], "Convite novo gerado. O link antigo parou.")
    return RedirectResponse(f"/mesas/{table_id}", status_code=303)


@router.get("/mesas/{table_id}/fundo")
async def table_background(request: Request, table_id: int):
    found = _member_table(request, table_id)
    if not found:
        raise HTTPException(404)
    table, _member = found
    name = table["background_file"] or ""
    if not _FILE_NAME.fullmatch(name):
        raise HTTPException(404)
    root = request.app.state.backgrounds.resolve()
    path = (root / name).resolve()
    if path.parent != root or not path.is_file():
        raise HTTPException(404)
    media = {"png": "image/png", "jpg": "image/jpeg", "gif": "image/gif", "webp": "image/webp"}[path.suffix[1:]]
    return FileResponse(
        path,
        media_type=media,
        headers={"Cache-Control": "private, no-cache, must-revalidate"},
    )


@router.get("/convite/{code}")
async def invite_page(request: Request, code: str):
    table = db.get_table_by_invite(request.state.conn, code)
    if not table:
        raise HTTPException(404)
    user = request.state.user
    already = bool(user and db.membership(request.state.conn, table["id"], user["id"]))
    return render(
        request,
        "convite.html",
        table=table,
        code=code,
        already=already,
        next_path=f"/convite/{code}",
    )


@router.post("/convite/{code}")
async def invite_join(request: Request, code: str):
    bounced = require_user(request)
    if bounced:
        return bounced
    form = await posted(request)
    if not csrf_ok(request, form):
        return _csrf_fail(request)
    table = db.get_table_by_invite(request.state.conn, code)
    if not table:
        raise HTTPException(404)
    db.join_table(request.state.conn, table["id"], request.state.user["id"])
    db.set_flash(request.state.conn, request.state.session["token"], "Você entrou na mesa.")
    return RedirectResponse(f"/mesas/{table['id']}", status_code=303)


@router.get("/mesas/{table_id}/fichas/nova")
async def new_sheet_form(request: Request, table_id: int):
    bounced = require_user(request)
    if bounced:
        return bounced
    found = _member_table(request, table_id)
    if not found:
        raise HTTPException(404)
    table, member = found
    return render(
        request,
        "ficha_form.html",
        scene_url=_scene_url(request, table),
        **_form_context(
            _blank(),
            table=table,
            action=f"/mesas/{table_id}/fichas",
            is_gm=member["role"] == "gm",
            errors=[],
            heading="Nova ficha",
        ),
    )


@router.post("/mesas/{table_id}/fichas")
async def create_sheet(request: Request, table_id: int):
    bounced = require_user(request)
    if bounced:
        return bounced
    found = _member_table(request, table_id)
    if not found:
        raise HTTPException(404)
    table, member = found
    form = await posted(request)
    if not csrf_ok(request, form):
        return _csrf_fail(request)
    return await _store(request, form, table=table, member=member, character=None)


@router.get("/fichas/{character_id}")
async def sheet_page(request: Request, character_id: int, roll: int = 0):
    bounced = require_user(request)
    if bounced:
        return bounced
    found = _play(request, character_id)
    if not found:
        raise HTTPException(404)
    character, table, member = found
    user = request.state.user
    level = access.view_level(user["id"], member, character)
    approved = _loads(character["approved_json"])
    pending = _loads(character["pending_json"]) if level == "all" else None
    draft = _loads(character["draft_json"]) if level == "all" else None
    shown = approved or pending or draft
    highlight = None
    if roll:
        row = db.get_roll(request.state.conn, roll)
        if row and row["character_id"] == character["id"]:
            highlight = row
    if rules.is_monster(shown):
        hp_max = rules.hp_max(shown) if shown else None
        hp_now = int(rules.current_hp(character, approved)) if approved and shown else None
        return render(
            request,
            "ficha_monstro.html",
            character=character,
            table=table,
            payload=shown,
            hp_now=hp_now,
            hp_max=hp_max,
            can_roll=access.can_roll(user["id"], member, character),
            can_adjust_hp=access.can_adjust_hp(user["id"], member, character),
            is_gm=member["role"] == "gm",
            highlight=highlight,
            scene_url=_scene_url(request, table),
            public_sheet=bool(character["is_public"]),
        )

    roll_pending = db.pending_request_for(request.state.conn, character["id"])
    pending_card = None
    if roll_pending:
        pending_card = _request_card(
            {
                **roll_pending,
                "approved_json": character["approved_json"],
                "owner_user_id": character["owner_user_id"],
                "owner_name": character["owner_name"],
            },
            user["id"],
        )

    derived = rules.derive(shown) if shown else None
    if approved and derived:
        hp_max = int(derived["pv"])
        hp_now = int(rules.current_hp(character, approved))
        pm_max = int(derived["pm"])
        pm_now = int(rules.current_pm(character, approved))
    else:
        hp_max = None
        hp_now = None
        pm_max = None
        pm_now = None
    return render(
        request,
        "ficha.html",
        character=character,
        table=table,
        payload=shown,
        derived=derived,
        hp_now=hp_now,
        hp_max=hp_max,
        pm_now=pm_now,
        pm_max=pm_max,
        pending_hp=character.get("pending_hp") if level == "all" else None,
        pending_pm=character.get("pending_pm") if level == "all" else None,
        groups=_grouped(shown) if shown else [],
        general=abilities.present_general(shown["general"]) if shown else None,
        use_targets=_table_sheets(request.state.conn, table["id"])[1]
        if shown and access.can_roll(user["id"], member, character)
        else [],
        weapons=[rules.WEAPONS[item] for item in shown["weapons"]] if shown else [],
        armor_label=_armor_label(shown) if shown else "",
        skills=rules.skill_rows(shown)
        if shown
        and (
            access.can_roll(user["id"], member, character)
            or access.can_request_roll(member, character, table, shown)
        )
        else [],
        attributes=rules.ATTRS,
        attr_names=rules.ATTR_NAMES,
        can_roll=access.can_roll(user["id"], member, character),
        can_request=access.can_request_roll(member, character, table, shown),
        can_fulfill=access.can_fulfill_request(user["id"], member, character),
        pending_request=pending_card,
        can_adjust_hp=access.can_adjust_hp(user["id"], member, character),
        can_edit=access.can_edit(user["id"], member, character),
        is_gm=member["role"] == "gm",
        is_owner=character["owner_user_id"] == user["id"],
        changes=rules.sheet_changes(approved, pending) if pending else [],
        awaiting=bool(character["pending_json"]) and level == "all",
        review_note=character["review_note"] if level == "all" else "",
        highlight=highlight,
        scene_url=_scene_url(request, table),
        public_sheet=bool(character["is_public"]),
    )


@router.get("/fichas/{character_id}/editar")
async def edit_sheet_form(request: Request, character_id: int):
    bounced = require_user(request)
    if bounced:
        return bounced
    found = _play(request, character_id)
    if not found:
        raise HTTPException(404)
    character, table, member = found
    if not access.can_edit(request.state.user["id"], member, character):
        raise HTTPException(404)
    approved = _loads(character["approved_json"]) or _loads(character["pending_json"]) or _loads(character["draft_json"])
    if rules.is_monster(approved):
        db.set_flash(request.state.conn, request.state.session["token"], "Ficha de monstro não usa o editor de jogador.")
        return RedirectResponse(f"/fichas/{character_id}", status_code=303)
    if member["role"] == "gm":
        source = _loads(character["pending_json"]) or _loads(character["approved_json"]) or _blank()
    else:
        source = (
            _loads(character["pending_json"])
            or _loads(character["draft_json"])
            or _loads(character["approved_json"])
            or _blank()
        )
    return render(
        request,
        "ficha_form.html",
        scene_url=_scene_url(request, table),
        **_form_context(
            source,
            table=table,
            action=f"/fichas/{character_id}",
            is_gm=member["role"] == "gm",
            errors=[],
            heading="Editar ficha",
        ),
    )


@router.post("/fichas/{character_id}")
async def save_sheet(request: Request, character_id: int):
    bounced = require_user(request)
    if bounced:
        return bounced
    found = _play(request, character_id)
    if not found:
        raise HTTPException(404)
    character, table, member = found
    if not access.can_edit(request.state.user["id"], member, character):
        raise HTTPException(404)
    form = await posted(request)
    if not csrf_ok(request, form):
        return _csrf_fail(request)
    return await _store(request, form, table=table, member=member, character=character)


@router.post("/fichas/{character_id}/aprovar")
async def approve_sheet(request: Request, character_id: int):
    bounced = require_user(request)
    if bounced:
        return bounced
    found = _play(request, character_id)
    if not found:
        raise HTTPException(404)
    character, _table, member = found
    if not access.can_review(member):
        raise HTTPException(status_code=403, detail="Só o mestre aceita a ficha.")
    form = await posted(request)
    if not csrf_ok(request, form):
        return _csrf_fail(request)
    if not character["pending_json"]:
        db.set_flash(request.state.conn, request.state.session["token"], "Não há proposta.")
    else:
        db.approve_character(request.state.conn, character_id)
        approved = json.loads(db.get_character(request.state.conn, character_id)["approved_json"])
        derived = rules.derive(approved)
        db.clamp_hp(request.state.conn, character_id, derived["pv"])
        db.clamp_pm(request.state.conn, character_id, derived["pm"])
        db.set_flash(request.state.conn, request.state.session["token"], "Proposta aceita.")
    return RedirectResponse(f"/fichas/{character_id}", status_code=303)


@router.post("/fichas/{character_id}/vida")
async def adjust_hp(request: Request, character_id: int):
    bounced = require_user(request)
    if bounced:
        return bounced
    found = _play(request, character_id)
    if not found:
        raise HTTPException(404)
    character, _table, member = found
    if not access.can_adjust_hp(request.state.user["id"], member, character):
        raise HTTPException(status_code=403, detail="Só o dono e o mestre mudam a vida.")
    form = await posted(request)
    if not csrf_ok(request, form):
        return _csrf_fail(request)
    payload = json.loads(character["approved_json"])
    maximum = rules.hp_max(payload)
    current = rules.current_hp(character, payload)
    target = _resource_target(form, current, maximum)
    if target is None:
        db.set_flash(request.state.conn, request.state.session["token"], "Informe a vida atual.")
        return RedirectResponse(f"/fichas/{character_id}", status_code=303)
    if member["role"] == "gm":
        db.set_hp(request.state.conn, character_id, target)
        db.set_flash(
            request.state.conn,
            request.state.session["token"],
            f"Vida: {current} → {target}/{maximum}.",
        )
    else:
        db.propose_hp(request.state.conn, character_id, target)
        db.set_flash(
            request.state.conn,
            request.state.session["token"],
            f"Pedido de vida {current} → {target}/{maximum} enviado ao mestre.",
        )
    return RedirectResponse(f"/fichas/{character_id}", status_code=303)


@router.post("/fichas/{character_id}/vida/aprovar")
async def approve_hp_change(request: Request, character_id: int):
    bounced = require_user(request)
    if bounced:
        return bounced
    found = _play(request, character_id)
    if not found:
        raise HTTPException(404)
    character, _table, member = found
    if not access.can_review(member):
        raise HTTPException(status_code=403, detail="Só o mestre aceita mudança de vida.")
    form = await posted(request)
    if not csrf_ok(request, form):
        return _csrf_fail(request)
    if character.get("pending_hp") is None:
        db.set_flash(request.state.conn, request.state.session["token"], "Não há pedido de vida.")
    else:
        payload = json.loads(character["approved_json"])
        maximum = rules.hp_max(payload)
        target = max(0, min(maximum, int(character["pending_hp"])))
        db.set_hp(request.state.conn, character_id, target)
        db.set_flash(request.state.conn, request.state.session["token"], f"Vida aceita: {target}/{maximum}.")
    return RedirectResponse(f"/fichas/{character_id}", status_code=303)


@router.post("/fichas/{character_id}/vida/recusar")
async def reject_hp_change(request: Request, character_id: int):
    bounced = require_user(request)
    if bounced:
        return bounced
    found = _play(request, character_id)
    if not found:
        raise HTTPException(404)
    character, _table, member = found
    if not access.can_review(member):
        raise HTTPException(status_code=403, detail="Só o mestre recusa mudança de vida.")
    form = await posted(request)
    if not csrf_ok(request, form):
        return _csrf_fail(request)
    if character.get("pending_hp") is None:
        db.set_flash(request.state.conn, request.state.session["token"], "Não há pedido de vida.")
    else:
        db.reject_hp(request.state.conn, character_id)
        db.set_flash(request.state.conn, request.state.session["token"], "Pedido de vida recusado.")
    return RedirectResponse(f"/fichas/{character_id}", status_code=303)


@router.post("/fichas/{character_id}/pm")
async def adjust_pm(request: Request, character_id: int):
    bounced = require_user(request)
    if bounced:
        return bounced
    found = _play(request, character_id)
    if not found:
        raise HTTPException(404)
    character, _table, member = found
    if not access.can_adjust_hp(request.state.user["id"], member, character):
        raise HTTPException(status_code=403, detail="Só o dono e o mestre mudam o PM.")
    form = await posted(request)
    if not csrf_ok(request, form):
        return _csrf_fail(request)
    payload = json.loads(character["approved_json"])
    if rules.is_monster(payload):
        raise HTTPException(status_code=400, detail="Monstro não usa PM.")
    maximum = rules.pm_max(payload)
    current = rules.current_pm(character, payload)
    target = _resource_target(form, current, maximum)
    if target is None:
        db.set_flash(request.state.conn, request.state.session["token"], "Informe o PM atual.")
        return RedirectResponse(f"/fichas/{character_id}", status_code=303)
    if member["role"] == "gm":
        db.set_pm(request.state.conn, character_id, target)
        db.set_flash(
            request.state.conn,
            request.state.session["token"],
            f"PM: {current} → {target}/{maximum}.",
        )
    else:
        db.propose_pm(request.state.conn, character_id, target)
        db.set_flash(
            request.state.conn,
            request.state.session["token"],
            f"Pedido de PM {current} → {target}/{maximum} enviado ao mestre.",
        )
    return RedirectResponse(f"/fichas/{character_id}", status_code=303)


@router.post("/fichas/{character_id}/pm/aprovar")
async def approve_pm_change(request: Request, character_id: int):
    bounced = require_user(request)
    if bounced:
        return bounced
    found = _play(request, character_id)
    if not found:
        raise HTTPException(404)
    character, _table, member = found
    if not access.can_review(member):
        raise HTTPException(status_code=403, detail="Só o mestre aceita mudança de PM.")
    form = await posted(request)
    if not csrf_ok(request, form):
        return _csrf_fail(request)
    if character.get("pending_pm") is None:
        db.set_flash(request.state.conn, request.state.session["token"], "Não há pedido de PM.")
    else:
        payload = json.loads(character["approved_json"])
        maximum = rules.pm_max(payload)
        target = max(0, min(maximum, int(character["pending_pm"])))
        db.set_pm(request.state.conn, character_id, target)
        db.set_flash(request.state.conn, request.state.session["token"], f"PM aceito: {target}/{maximum}.")
    return RedirectResponse(f"/fichas/{character_id}", status_code=303)


@router.post("/fichas/{character_id}/pm/recusar")
async def reject_pm_change(request: Request, character_id: int):
    bounced = require_user(request)
    if bounced:
        return bounced
    found = _play(request, character_id)
    if not found:
        raise HTTPException(404)
    character, _table, member = found
    if not access.can_review(member):
        raise HTTPException(status_code=403, detail="Só o mestre recusa mudança de PM.")
    form = await posted(request)
    if not csrf_ok(request, form):
        return _csrf_fail(request)
    if character.get("pending_pm") is None:
        db.set_flash(request.state.conn, request.state.session["token"], "Não há pedido de PM.")
    else:
        db.reject_pm(request.state.conn, character_id)
        db.set_flash(request.state.conn, request.state.session["token"], "Pedido de PM recusado.")
    return RedirectResponse(f"/fichas/{character_id}", status_code=303)


@router.post("/fichas/{character_id}/recusar")
async def reject_sheet(request: Request, character_id: int):
    bounced = require_user(request)
    if bounced:
        return bounced
    found = _play(request, character_id)
    if not found:
        raise HTTPException(404)
    character, _table, member = found
    if not access.can_review(member):
        raise HTTPException(status_code=403, detail="Só o mestre recusa a ficha.")
    form = await posted(request)
    if not csrf_ok(request, form):
        return _csrf_fail(request)
    if not character["pending_json"]:
        db.set_flash(request.state.conn, request.state.session["token"], "Não há proposta.")
    else:
        note = str(form.get("note") or "").strip()[:300] or "O mestre recusou a proposta."
        db.reject_character(request.state.conn, character_id, note)
        db.set_flash(request.state.conn, request.state.session["token"], "Proposta recusada.")
    return RedirectResponse(f"/fichas/{character_id}", status_code=303)


@router.post("/fichas/{character_id}/publica")
async def publish_sheet(request: Request, character_id: int):
    bounced = require_user(request)
    if bounced:
        return bounced
    found = _play(request, character_id)
    if not found:
        raise HTTPException(404)
    character, _table, member = found
    if not access.can_review(member):
        raise HTTPException(status_code=403, detail="Só o mestre mostra a ficha para a mesa.")
    form = await posted(request)
    if not csrf_ok(request, form):
        return _csrf_fail(request)
    want = str(form.get("public") or "") == "1"
    if want and not character["approved_json"]:
        db.set_flash(
            request.state.conn,
            request.state.session["token"],
            "A ficha precisa estar aceita antes de ficar pública.",
        )
    else:
        db.set_public(request.state.conn, character_id, want)
        db.set_flash(
            request.state.conn,
            request.state.session["token"],
            "A mesa pode ver esta ficha." if want else "A ficha voltou a ser só de vocês.",
        )
    return RedirectResponse(f"/fichas/{character_id}", status_code=303)


_DISCORD_SNOWFLAKE = re.compile(r"^\d{17,20}$")


@router.post("/fichas/{character_id}/vincular")
async def link_sheet(request: Request, character_id: int):
    bounced = require_user(request)
    if bounced:
        return bounced
    found = _play(request, character_id)
    if not found:
        raise HTTPException(404)
    character, table, member = found
    if not access.can_review(member):
        raise HTTPException(status_code=403, detail="Só o mestre vincula a ficha ao Discord.")
    form = await posted(request)
    if not csrf_ok(request, form):
        return _csrf_fail(request)
    discord_id = str(form.get("discord_id") or "").strip()
    if not _DISCORD_SNOWFLAKE.match(discord_id):
        db.set_flash(
            request.state.conn,
            request.state.session["token"],
            "Informe o Discord user ID (17 a 20 dígitos).",
        )
        return RedirectResponse(f"/fichas/{character_id}", status_code=303)
    owner = db.ensure_discord_user(request.state.conn, discord_id)
    db.join_table(request.state.conn, table["id"], owner["id"])
    db.set_character_owner(request.state.conn, character_id, owner["id"])
    db.set_flash(
        request.state.conn,
        request.state.session["token"],
        f"Ficha vinculada a {owner['username']} ({discord_id}).",
    )
    return RedirectResponse(f"/fichas/{character_id}", status_code=303)


@router.post("/fichas/{character_id}/pedir")
async def request_roll(request: Request, character_id: int):
    bounced = require_user(request)
    if bounced:
        return bounced
    found = _play(request, character_id)
    if not found:
        raise HTTPException(404)
    character, table, member = found
    payload = _loads(character["approved_json"])
    if not access.can_request_roll(member, character, table, payload):
        raise HTTPException(status_code=403, detail="Só o mestre pede dado de ficha com jogador associado.")
    form = await posted(request)
    if not csrf_ok(request, form):
        return _csrf_fail(request)
    assert payload is not None
    try:
        spec = _spec_from_form(form, payload)
    except ValueError as exc:
        db.set_flash(request.state.conn, request.state.session["token"], str(exc))
        return RedirectResponse(f"/fichas/{character_id}", status_code=303)
    db.add_roll_request(
        request.state.conn,
        table_id=table["id"],
        character_id=character["id"],
        requested_by=request.state.user["id"],
        kind=spec["kind"],
        key=spec["key"],
        attribute=spec["attribute"],
        mode=spec["mode"],
        label=spec["label"],
    )
    status = await _announce_request(table, character, spec)
    note = {
        "ok": "Pedido enviado. O Discord também recebeu.",
        "fail": "Pedido enviado. O Discord não recebeu.",
    }.get(status, "Pedido enviado.")
    db.set_flash(request.state.conn, request.state.session["token"], note)
    return RedirectResponse(f"/fichas/{character_id}", status_code=303)


@router.post("/pedidos/{request_id}/rolar")
async def fulfill_request(request: Request, request_id: int):
    bounced = require_user(request)
    if bounced:
        return bounced
    row = db.get_roll_request(request.state.conn, request_id)
    if not row or row["status"] != "pending":
        raise HTTPException(404)
    found = _play(request, row["character_id"])
    if not found:
        raise HTTPException(404)
    character, table, member = found
    if not access.can_fulfill_request(request.state.user["id"], member, character):
        raise HTTPException(status_code=403, detail="Só o jogador desta ficha rola o pedido.")
    form = await posted(request)
    if not csrf_ok(request, form):
        return _csrf_fail(request)
    payload = json.loads(character["approved_json"])
    try:
        result = rolls.roll_check(
            payload,
            kind=row["kind"],
            key=row["key"],
            attribute=row["attribute"],
            mode=row["mode"],
            rng=request.app.state.rng,
        )
    except ValueError as exc:
        db.set_flash(request.state.conn, request.state.session["token"], str(exc))
        return RedirectResponse(f"/fichas/{character['id']}", status_code=303)
    roll_id, _summary, _detail, status = await _publish_roll(
        request.state.conn,
        table,
        character,
        request.state.user["id"],
        payload,
        result,
    )
    db.fulfill_roll_request(request.state.conn, request_id, roll_id)
    note = {"ok": "Enviado ao Discord.", "fail": "O Discord não recebeu a rolagem."}.get(status, "")
    if note:
        db.set_flash(request.state.conn, request.state.session["token"], note)
    return RedirectResponse(f"/fichas/{character['id']}?roll={roll_id}", status_code=303)


@router.post("/pedidos/{request_id}/cancelar")
async def cancel_request(request: Request, request_id: int):
    bounced = require_user(request)
    if bounced:
        return bounced
    row = db.get_roll_request(request.state.conn, request_id)
    if not row or row["status"] != "pending":
        raise HTTPException(404)
    found = _play(request, row["character_id"])
    if not found:
        raise HTTPException(404)
    character, table, member = found
    if not access.can_review(member):
        raise HTTPException(status_code=403, detail="Só o mestre cancela o pedido.")
    form = await posted(request)
    if not csrf_ok(request, form):
        return _csrf_fail(request)
    db.cancel_roll_request(request.state.conn, request_id)
    db.set_flash(request.state.conn, request.state.session["token"], "Pedido cancelado.")
    nxt = str(form.get("next") or "")
    if nxt == "mesa":
        return RedirectResponse(f"/mesas/{table['id']}", status_code=303)
    return RedirectResponse(f"/fichas/{character['id']}", status_code=303)


@router.post("/fichas/{character_id}/rolar")
async def roll_sheet(request: Request, character_id: int):
    bounced = require_user(request)
    if bounced:
        return bounced
    found = _play(request, character_id)
    if not found:
        raise HTTPException(404)
    character, table, member = found
    if not access.can_roll(request.state.user["id"], member, character):
        detail = "Essa ficha ainda não rola." if not character["approved_json"] else "Só o dono e o mestre rolam esta ficha."
        raise HTTPException(status_code=403, detail=detail)
    form = await posted(request)
    wants_json = "application/json" in request.headers.get("accept", "")
    if not csrf_ok(request, form):
        if wants_json:
            return JSONResponse(
                {"summary": "Rolagem", "detail": "Essa ação expirou. Recarregue a página.", "note": ""},
                status_code=403,
            )
        return _csrf_fail(request)
    payload = json.loads(character["approved_json"])
    raw = str(form.get("roll") or "")
    mode = str(form.get("mode") or "normal")
    try:
        if raw.startswith("monster:"):
            if not rules.is_monster(payload):
                raise ValueError("Essa ficha não é de monstro.")
            _, special_id, what = raw.split(":", 2)
            result = rolls.roll_monster(
                payload,
                special_id=special_id,
                what=what,
                mode=mode,
                rng=request.app.state.rng,
            )
        elif rules.is_monster(payload):
            raise ValueError("Use as ações especiais do monstro.")
        elif raw.startswith("attr:"):
            attribute = raw.split(":", 1)[1]
            result = rolls.roll_check(
                payload,
                kind="attr",
                key=attribute,
                attribute=attribute,
                mode=mode,
                rng=request.app.state.rng,
            )
        elif raw.startswith("skill:"):
            skill_id = raw.split(":", 1)[1]
            skill = rules.SKILL_BY_ID.get(skill_id)
            if skill is None:
                raise ValueError("Perícia inválida.")
            attribute = skill["attributes"][0] if len(skill["attributes"]) == 1 else str(form.get(f"attr_{skill_id}") or "")
            result = rolls.roll_check(
                payload,
                kind="skill",
                key=skill_id,
                attribute=attribute,
                mode=mode,
                rng=request.app.state.rng,
            )
        else:
            raise ValueError("Escolha o que rolar.")
    except ValueError as exc:
        if wants_json:
            return JSONResponse({"summary": "Rolagem", "detail": str(exc), "note": ""}, status_code=400)
        db.set_flash(request.state.conn, request.state.session["token"], str(exc))
        return RedirectResponse(f"/fichas/{character_id}", status_code=303)
    summary, detail = rolls.describe(payload["name"], result)
    status = "off"
    if table["webhook_url"]:
        try:
            await discord_hook.post_webhook(
                table["webhook_url"],
                discord_hook.embed_payload(table["name"], summary, detail),
            )
            status = "ok"
        except Exception:
            status = "fail"
    roll_id = db.add_roll(
        request.state.conn,
        table["id"],
        character["id"],
        request.state.user["id"],
        summary,
        detail,
        status,
    )
    note = {"ok": "Enviado ao Discord.", "fail": "O Discord não recebeu a rolagem."}.get(status, "")
    if wants_json:
        return JSONResponse({"summary": summary, "detail": detail, "note": note})
    if note:
        db.set_flash(request.state.conn, request.state.session["token"], note)
    return RedirectResponse(f"/fichas/{character_id}?roll={roll_id}", status_code=303)


@router.post("/fichas/{character_id}/usar")
async def use_ability(request: Request, character_id: int):
    bounced = require_user(request)
    if bounced:
        return bounced
    found = _play(request, character_id)
    if not found:
        raise HTTPException(404)
    character, table, member = found
    if not access.can_roll(request.state.user["id"], member, character):
        detail = "Essa ficha ainda não usa habilidade." if not character["approved_json"] else "Só o dono e o mestre usam esta ficha."
        raise HTTPException(status_code=403, detail=detail)
    form = await posted(request)
    wants_json = "application/json" in request.headers.get("accept", "")
    if not csrf_ok(request, form):
        if wants_json:
            return JSONResponse(
                {"summary": "Uso", "detail": "Essa ação expirou. Recarregue a página.", "note": ""},
                status_code=403,
            )
        return _csrf_fail(request)
    payload = json.loads(character["approved_json"])
    if rules.is_monster(payload):
        raise HTTPException(status_code=400, detail="Monstro não usa disciplina.")
    raw_targets = form.getlist("target") if hasattr(form, "getlist") else []
    target_ids: list[int] = []
    for raw in raw_targets:
        try:
            target_ids.append(int(str(raw)))
        except ValueError:
            continue
    sheets, _targets = _table_sheets(request.state.conn, table["id"])
    try:
        result = abilities.resolve(
            payload,
            character,
            str(form.get("ability") or ""),
            target_ids=target_ids,
            sheets=sheets,
            rng=request.app.state.rng,
            mode=str(form.get("mode") or ""),
        )
    except ValueError as exc:
        if wants_json:
            return JSONResponse({"summary": "Uso", "detail": str(exc), "note": "", "reload": False}, status_code=400)
        db.set_flash(request.state.conn, request.state.session["token"], str(exc))
        return RedirectResponse(f"/fichas/{character_id}", status_code=303)
    if result["pm"] is not None:
        db.set_pm(request.state.conn, character_id, int(result["pm"]))
    for heal in result["heals"]:
        db.set_hp(request.state.conn, int(heal["id"]), int(heal["hp"]))
    summary, detail = result["summary"], result["detail"]
    status = "off"
    if table["webhook_url"]:
        try:
            await discord_hook.post_webhook(
                table["webhook_url"],
                discord_hook.embed_payload(table["name"], summary, detail, kind="Uso"),
            )
            status = "ok"
        except Exception:
            status = "fail"
    roll_id = db.add_roll(
        request.state.conn,
        table["id"],
        character["id"],
        request.state.user["id"],
        summary,
        detail,
        status,
    )
    note = {"ok": "Enviado ao Discord.", "fail": "O Discord não recebeu o uso."}.get(status, "")
    if wants_json:
        return JSONResponse({"summary": summary, "detail": detail, "note": note, "reload": True})
    if note:
        db.set_flash(request.state.conn, request.state.session["token"], note)
    return RedirectResponse(f"/fichas/{character_id}?roll={roll_id}", status_code=303)


@router.get("/favicon.ico")
async def favicon():
    from fastapi.responses import Response

    return Response(status_code=204)
