"""Login Discord, escopo identify."""

from __future__ import annotations

from urllib.parse import urlencode

import httpx

AUTHORIZE = "https://discord.com/api/oauth2/authorize"
TOKEN = "https://discord.com/api/oauth2/token"
ME = "https://discord.com/api/users/@me"


def authorize_url(cfg, state: str) -> str:
    query = urlencode(
        {
            "client_id": cfg.client_id,
            "redirect_uri": cfg.redirect_uri,
            "response_type": "code",
            "scope": "identify",
            "state": state,
        }
    )
    return f"{AUTHORIZE}?{query}"


async def fetch_identity(cfg, code: str) -> dict:
    async with httpx.AsyncClient(timeout=10, follow_redirects=False) as client:
        token_response = await client.post(
            TOKEN,
            data={
                "client_id": cfg.client_id,
                "client_secret": cfg.client_secret,
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": cfg.redirect_uri,
            },
        )
        token_response.raise_for_status()
        access = token_response.json()["access_token"]
        me = await client.get(ME, headers={"Authorization": f"Bearer {access}"})
        me.raise_for_status()
        return me.json()
