"""Servidor das mesas. Login Discord, fichas e rolagens."""

from __future__ import annotations

import asyncio
import os
import random
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from mesas.app import db, discord_presence, security
from mesas.app.routes import render, router

COOKIE = "mesas_session"
MAX_AGE = 60 * 24 * 60 * 60
ROOT = Path(__file__).resolve().parents[1]


@dataclass
class DiscordConfig:
    client_id: str = ""
    client_secret: str = ""
    redirect_uri: str = ""
    bot_token: str = ""
    public_key: str = ""
    application_id: str = ""


def load_env() -> None:
    path = ROOT / ".env"
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if not text or text.startswith("#") or "=" not in text:
            continue
        key, value = text.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def create_app(
    db_path: Path | None = None,
    session_secret: str | None = None,
    discord: DiscordConfig | None = None,
    https_only: bool | None = None,
) -> FastAPI:
    if session_secret is None:
        session_secret = os.environ.get("SESSION_SECRET", "")
    if not session_secret:
        raise RuntimeError("Defina SESSION_SECRET")
    if discord is None:
        discord = DiscordConfig(
            client_id=os.environ.get("DISCORD_CLIENT_ID", ""),
            client_secret=os.environ.get("DISCORD_CLIENT_SECRET", ""),
            redirect_uri=os.environ.get("DISCORD_REDIRECT_URI", ""),
            bot_token=os.environ.get("DISCORD_BOT_TOKEN", ""),
            public_key=os.environ.get("DISCORD_PUBLIC_KEY", ""),
            application_id=os.environ.get("DISCORD_APPLICATION_ID", "")
            or os.environ.get("DISCORD_CLIENT_ID", ""),
        )
    if https_only is None:
        https_only = os.environ.get("MESAS_HTTPS") == "1"
    if db_path is None:
        env_path = os.environ.get("MESAS_DATABASE", "")
        db_path = Path(env_path) if env_path else ROOT / "data" / "app.db"

    db_path.parent.mkdir(parents=True, exist_ok=True)
    backgrounds = db_path.parent / "backgrounds"
    backgrounds.mkdir(parents=True, exist_ok=True)
    conn = db.connect(db_path)
    try:
        db.init_db(conn)
    finally:
        conn.close()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        stop = asyncio.Event()
        task = None
        token = getattr(app.state.discord, "bot_token", "") or ""
        if token:
            task = asyncio.create_task(discord_presence.run_presence(token, stop=stop))
        try:
            yield
        finally:
            stop.set()
            if task is not None:
                task.cancel()
                try:
                    await asyncio.wait_for(task, timeout=2)
                except (asyncio.CancelledError, asyncio.TimeoutError):
                    pass

    app = FastAPI(title="Mesas", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.db_path = db_path
    app.state.session_secret = session_secret
    app.state.discord = discord
    app.state.https_only = https_only
    app.state.backgrounds = backgrounds
    app.state.rng = random.SystemRandom()
    app.mount("/static", StaticFiles(directory=str(Path(__file__).parent / "static")), name="static")

    @app.middleware("http")
    async def fresh_assets(request: Request, call_next):
        response = await call_next(request)
        path = request.url.path
        if path.startswith("/static/") and path.endswith((".css", ".js", ".html")):
            response.headers["Cache-Control"] = "no-cache, must-revalidate"
        return response

    @app.middleware("http")
    async def bind_session(request: Request, call_next):
        connection = db.connect(db_path)
        request.state.conn = connection
        request.state.clear_cookie = False
        request.state.cookie_token = None
        try:
            raw = request.cookies.get(COOKIE)
            token = security.unseal(raw, session_secret) if raw else None
            session = db.get_session(connection, token) if token else None
            if session is None:
                token = db.create_session(connection)
                session = db.get_session(connection, token)
            else:
                db.touch_session(connection, token)
            request.state.session = session
            request.state.cookie_token = token
            request.state.user = db.get_user(connection, session["user_id"])
            response = await call_next(request)
            # Discord Interactions não usa cookie de sessão.
            if request.url.path == "/discord/interactions":
                return response
            if request.state.clear_cookie:
                response.delete_cookie(COOKIE, path="/")
            elif request.state.cookie_token:
                response.set_cookie(
                    COOKIE,
                    security.seal(request.state.cookie_token, session_secret),
                    max_age=MAX_AGE,
                    httponly=True,
                    samesite="lax",
                    secure=https_only,
                    path="/",
                )
            return response
        finally:
            connection.close()

    @app.exception_handler(HTTPException)
    async def on_http(request: Request, exc: HTTPException):
        if not hasattr(request.state, "conn"):
            return HTMLResponse("Não achado.", status_code=exc.status_code)
        if exc.status_code == 404:
            return render(
                request,
                "erro.html",
                status_code=404,
                title="Não achado",
                message="Isso não está nesta mesa.",
            )
        if exc.status_code == 403:
            detail = exc.detail if isinstance(exc.detail, str) else "Não deu."
            return render(request, "erro.html", status_code=403, title="Não deu", message=detail)
        return HTMLResponse(str(exc.detail), status_code=exc.status_code)

    app.include_router(router)
    return app


class LazyApp:
    def __init__(self) -> None:
        self._app = None

    async def __call__(self, scope, receive, send):
        if self._app is None:
            load_env()
            self._app = create_app()
        await self._app(scope, receive, send)


app = LazyApp()
