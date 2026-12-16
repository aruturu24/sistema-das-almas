"""Webhook de rolagem. Só aceita URL de webhook do Discord."""

from __future__ import annotations

from urllib.parse import urlsplit, urlunsplit

import httpx

_HOSTS = {"discord.com", "discordapp.com"}


def normalize_webhook(url: str) -> str:
    text = (url or "").strip()
    if not text:
        return ""
    if len(text) > 300 or not _allowed(text):
        raise ValueError("Webhook precisa ser um link https://discord.com/api/webhooks/…")
    parts = urlsplit(text)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, parts.query, ""))


def _allowed(url: str) -> bool:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if parts.username or parts.password:
        return False
    if parts.scheme != "https" or host not in _HOSTS:
        return False
    if parts.port not in (None, 443):
        return False
    return parts.path.startswith("/api/webhooks/") and len(parts.path) > len("/api/webhooks/")


def embed_payload(table_name: str, summary: str, detail: str, *, kind: str = "Rolagem") -> dict:
    return {
        "embeds": [
            {
                "title": f"{kind} · {table_name}",
                "description": f"**{summary}**\n{detail}",
                "color": 0xF0E442 if kind == "Pedido" else 0x00F0FF,
            }
        ]
    }


def request_payload(table_name: str, summary: str, detail: str, discord_id: str) -> dict:
    payload = embed_payload(table_name, summary, detail, kind="Pedido")
    payload["content"] = f"<@{discord_id}> use `/pedido` no Discord ou o botão no site."
    return payload


async def post_webhook(url: str, payload: dict) -> None:
    async with httpx.AsyncClient(timeout=8, follow_redirects=False) as client:
        response = await client.post(url, json=payload)
    if response.status_code >= 300:
        raise RuntimeError(f"webhook {response.status_code}")
