"""Mantém o bot online no Discord via Gateway (só presença; slash continua no HTTP)."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

import websockets

log = logging.getLogger("mesas.discord_presence")

GATEWAY = "wss://gateway.discord.gg/?v=10&encoding=json"
IDENTIFY = 2
HEARTBEAT = 1
HELLO = 10
HEARTBEAT_ACK = 11
RECONNECT = 7
INVALID_SESSION = 9
DISPATCH = 0


async def run_presence(token: str, *, stop: asyncio.Event | None = None) -> None:
    """Conecta, identifica e late até `stop` (ou cancelamento). Reconecta sozinho."""
    if not token:
        return
    done = stop or asyncio.Event()
    while not done.is_set():
        try:
            await _session(token, done)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.warning("Gateway caiu (%s); reconectando em 5s", exc)
        if done.is_set():
            break
        try:
            await asyncio.wait_for(done.wait(), timeout=5)
        except asyncio.TimeoutError:
            pass


async def _session(token: str, done: asyncio.Event) -> None:
    async with websockets.connect(GATEWAY, max_size=2**22, open_timeout=20, close_timeout=2) as ws:
        hello = await _recv(ws)
        if hello.get("op") != HELLO:
            raise RuntimeError(f"Esperava Hello, veio {hello.get('op')}")
        interval = float(hello["d"]["heartbeat_interval"]) / 1000.0
        seq: int | None = None
        ack = asyncio.Event()
        ack.set()

        async def heartbeat() -> None:
            while not done.is_set():
                if not ack.is_set():
                    raise RuntimeError("Heartbeat ACK ausente")
                ack.clear()
                await ws.send(json.dumps({"op": HEARTBEAT, "d": seq}))
                try:
                    await asyncio.wait_for(done.wait(), timeout=interval)
                    return
                except asyncio.TimeoutError:
                    pass

        hb_task = asyncio.create_task(heartbeat())
        try:
            await ws.send(
                json.dumps(
                    {
                        "op": IDENTIFY,
                        "d": {
                            "token": token,
                            "intents": 0,
                            "properties": {"os": "windows", "browser": "mesas", "device": "mesas"},
                            "presence": {
                                "status": "online",
                                "activities": [],
                                "afk": False,
                                "since": None,
                            },
                        },
                    }
                )
            )
            while not done.is_set():
                recv_task = asyncio.create_task(ws.recv())
                stop_task = asyncio.create_task(done.wait())
                try:
                    finished, pending = await asyncio.wait(
                        {recv_task, stop_task},
                        return_when=asyncio.FIRST_COMPLETED,
                        timeout=interval + 5,
                    )
                except asyncio.CancelledError:
                    recv_task.cancel()
                    stop_task.cancel()
                    raise
                for task in pending:
                    task.cancel()
                if not finished or stop_task in finished:
                    return
                if recv_task not in finished:
                    raise RuntimeError("Timeout no Gateway")
                raw = recv_task.result()
                payload = json.loads(raw)
                op = payload.get("op")
                if payload.get("s") is not None:
                    seq = payload["s"]
                if op == HEARTBEAT_ACK:
                    ack.set()
                elif op == RECONNECT:
                    return
                elif op == INVALID_SESSION:
                    await asyncio.sleep(2)
                    return
                elif op == DISPATCH and payload.get("t") == "READY":
                    user = (payload.get("d") or {}).get("user") or {}
                    log.warning("Bot online: %s", user.get("username") or "?")
                elif op == HEARTBEAT:
                    await ws.send(json.dumps({"op": HEARTBEAT, "d": seq}))
                    ack.set()
        finally:
            hb_task.cancel()
            try:
                await hb_task
            except (asyncio.CancelledError, Exception):
                pass
            try:
                await ws.close()
            except Exception:
                pass


async def _recv(ws) -> dict[str, Any]:
    return json.loads(await ws.recv())
