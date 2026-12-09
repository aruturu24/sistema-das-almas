"""One-shot: adiciona o Guardião (ficha monstro) na Academia de Valedouro."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from mesas.app import db, rules  # noqa: E402

DB_PATH = Path(__file__).resolve().parents[1] / "data" / "app.db"
TABLE_NAME = "Academia de Valedouro"

PAYLOAD = {
    "sheet": "monster",
    "name": "Guardião",
    "concept": "Defensor da boca da caverna · monstro-território",
    "level": 7,
    "pv": 88,
    "ca": 18,
    "actions_pool": 4,
    "movement": "2 (só no limiar)",
    "attack_bonus": 9,
    "cd": 15,
    "xp": 1800,
    "traits": [
        "Imune a medo e veneno mundano.",
        "Imune a magia (feitiços, dano mágico e efeitos mágicos não o afetam).",
        "Crítico ou ácido mundano: +1d8 extra (juntas da pedra). Sem resistência a cortante.",
        "Âncora: se empurrado para fora, no início do turno volta 2 grid em direção à boca (sem gastar ação).",
        "Fora da caverna: perde Selar, Estalactites, Sopro, Eco e Revidar — só Mãos de Rocha.",
        "Morre a 0 PV (sem a regra de 1 rodada dos jogadores).",
        "Eco do Limiar (início do combate, sem ação): no 1º round, criaturas a 6 grid da boca TDD SAB CD 13 ou Hesitantes 1 rodada.",
    ],
    "specials": [
        {
            "id": "maos",
            "name": "Mãos de Rocha",
            "cost": "1 ação",
            "kind": "attack",
            "bonus": 9,
            "damage": "2d8+5",
            "effect": "Acerto: alvo TDD FOR CD 15 ou fica preso adjacente (sem deslocamento; gasta 1 ação + novo TDD FOR CD 15 para soltar). Só 1 preso por vez.",
        },
        {
            "id": "estalactites",
            "name": "Estalactites",
            "cost": "1 ação",
            "kind": "effect",
            "damage": "3d8",
            "effect": "Linha 4 grid ou área 2×2 no chão da caverna: 3d8 (TDD DES CD 15 pela metade). A área vira terreno difícil até o fim do próximo turno do Guardião.",
        },
        {
            "id": "sopro",
            "name": "Sopro de Poeira",
            "cost": "1 ação",
            "kind": "effect",
            "effect": "Cone 3 grid a partir da boca: TDD CON CD 14 ou cego 1 rodada (falha por 5+ → também −2 acerto na rodada seguinte).",
        },
        {
            "id": "selar",
            "name": "Selar a Boca",
            "cost": "2 ações",
            "kind": "effect",
            "effect": "1×/combate. Portão de pedra 2×3 na entrada: CA 16, PV 30. Enquanto em pé, ninguém entra nem sai pela boca.",
        },
        {
            "id": "colapso",
            "name": "Colapso",
            "cost": "3 ações",
            "kind": "effect",
            "damage": "4d10",
            "effect": "1×/combate, só com ≤35 PV. Raio 3 grid: 4d10 (TDD DES CD 16 pela metade). Depois CA dele vira 16.",
        },
        {
            "id": "revidar",
            "name": "Revidar a Pedra",
            "cost": "Resposta 1×/rodada",
            "kind": "response",
            "damage": "1d8",
            "effect": "Quando sofre ataque corpo a corpo: atacante leva 1d8 e é empurrado 1 grid (TDD FOR CD 14 anula só o empurrão). Não gasta do pool.",
        },
    ],
    "notes": "Chefão de caverna. Não usa Raiz/PD/Geral. Role acerto/dano nas ações especiais.",
}


def main() -> None:
    assert rules.is_monster(PAYLOAD)
    assert rules.hp_max(PAYLOAD) == 88
    conn = db.connect(DB_PATH)
    try:
        table = conn.execute("SELECT id FROM tables WHERE name = ?", (TABLE_NAME,)).fetchone()
        if table is None:
            raise SystemExit(f"Mesa {TABLE_NAME!r} não encontrada.")
        table_id = int(table["id"])
        gm = conn.execute(
            "SELECT user_id FROM memberships WHERE table_id = ? AND role = 'gm' LIMIT 1",
            (table_id,),
        ).fetchone()
        if gm is None:
            raise SystemExit("Mesa sem mestre.")
        existing = conn.execute(
            """SELECT id FROM characters
               WHERE table_id = ? AND approved_json LIKE '%\"name\": \"Guardião\"%'""",
            (table_id,),
        ).fetchone()
        if existing:
            print(f"Guardião já existe: /fichas/{existing['id']}")
            return
        payload = json.dumps(PAYLOAD, ensure_ascii=False)
        character_id = db.insert_character(conn, table_id, int(gm["user_id"]), payload, approved=True)
        db.set_hp(conn, character_id, 88)
        print(f"Guardião criado: /fichas/{character_id}")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
