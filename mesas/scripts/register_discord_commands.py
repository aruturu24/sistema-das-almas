"""Registra /ficha, /rolar, /pedir, /pedido, /disciplina e /mesa no Discord (global ou em um guild)."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent))

from mesas.app.discord_bot import COMMANDS  # noqa: E402
from mesas.app.main import load_env  # noqa: E402


def main() -> int:
    load_env()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--guild", help="Guild ID para registro rápido (só nesse servidor)")
    parser.add_argument(
        "--clear-guild",
        metavar="GUILD_ID",
        help="Apaga comandos desse guild (tira duplicata com os globais)",
    )
    args = parser.parse_args()

    app_id = os.environ.get("DISCORD_APPLICATION_ID") or os.environ.get("DISCORD_CLIENT_ID", "")
    token = os.environ.get("DISCORD_BOT_TOKEN", "")
    if not app_id or not token:
        print("Defina DISCORD_APPLICATION_ID (ou CLIENT_ID) e DISCORD_BOT_TOKEN no mesas/.env.")
        return 1

    headers = {"Authorization": f"Bot {token}"}

    if args.clear_guild:
        clear_url = f"https://discord.com/api/v10/applications/{app_id}/guilds/{args.clear_guild}/commands"
        cleared = httpx.put(clear_url, headers=headers, json=[], timeout=30)
        if cleared.status_code >= 300:
            print(f"Falhou ao limpar guild ({cleared.status_code}): {cleared.text}")
            return 1
        print(f"Comandos do guild {args.clear_guild} apagados.")

    if args.guild:
        url = f"https://discord.com/api/v10/applications/{app_id}/guilds/{args.guild}/commands"
        where = f"guild {args.guild}"
    else:
        url = f"https://discord.com/api/v10/applications/{app_id}/commands"
        where = "global"

    # Com --clear-guild sem --guild, ainda atualiza o global (autocomplete etc.).
    response = httpx.put(url, headers=headers, json=COMMANDS, timeout=30)
    if response.status_code >= 300:
        print(f"Falhou ({response.status_code}): {response.text}")
        return 1
    names = ", ".join(item["name"] for item in response.json())
    print(f"Comandos registrados ({where}): {names}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
