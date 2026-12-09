"""Cria a mesa Academia de Valedouro e as fichas dos jogadores."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from mesas.app import db, rules  # noqa: E402

DB_PATH = Path(__file__).resolve().parents[1] / "data" / "app.db"
TABLE_NAME = "Academia de Valedouro"

SHEETS = [
    {
        "name": "Fiorella",
        "concept": "Trilha",
        "level": 1,
        "attrs": {"FOR": 1, "DES": 4, "CON": 1, "INT": 0, "SAB": 3, "CAR": 0},
        "nodes": ["trilha/sombra"],
        "general": "passo-fantasma",
        "weapons": [],
        "armor": {"tier": "nenhuma", "bonus": 0},
        "shield": False,
        "notes": "",
    },
    {
        "name": "Ren",
        "concept": "Insight",
        "level": 1,
        "attrs": {"FOR": 3, "DES": 3, "CON": 2, "INT": 4, "SAB": -1, "CAR": -2},
        "nodes": ["insight/estrategista"],
        "general": "memoria-de-ferro",
        "weapons": [],
        "armor": {"tier": "nenhuma", "bonus": 0},
        "shield": False,
        "notes": "",
    },
    {
        "name": "Krakatoá",
        "concept": "Arcana",
        "level": 1,
        "attrs": {"FOR": 0, "DES": 3, "CON": 2, "INT": 4, "SAB": 0, "CAR": 0},
        "nodes": ["arcana/evocacao"],
        "general": "respiro-curto",
        "weapons": [],
        "armor": {"tier": "nenhuma", "bonus": 0},
        "shield": False,
        "notes": "",
    },
    {
        "name": "Barthos",
        "concept": "Duelista",
        "level": 1,
        "attrs": {"FOR": 0, "DES": 3, "CON": 2, "INT": 4, "SAB": 0, "CAR": 0},
        "nodes": ["corpo/duelista"],
        "general": "maos-firmes",
        "weapons": [],
        "armor": {"tier": "nenhuma", "bonus": 0},
        "shield": False,
        "notes": "Vantagens de classe: +1 em acerto corpo a corpo / +2 em duelos ritualizados.",
    },
    {
        "name": "Corvuk Vitalis",
        "concept": "Elo",
        "level": 1,
        "attrs": {"FOR": 0, "DES": 2, "CON": 1, "INT": 3, "SAB": 1, "CAR": 3},
        "nodes": ["voz/elo"],
        "general": "voz-de-comando",
        "weapons": [],
        "armor": {"tier": "nenhuma", "bonus": 0},
        "shield": False,
        "notes": "",
    },
    {
        "name": "Zveroboi (Зверобой)",
        "concept": "Tiefling · Evocação/Chama · Duelista · 19 anos",
        "level": 3,
        "attrs": {"FOR": 2, "DES": 1, "CON": 1, "INT": 4, "SAB": 1, "CAR": 2},
        "nodes": ["arcana/evocacao", "arcana/chama", "corpo/duelista"],
        "general": "lingua-afiada",
        "weapons": [],
        "armor": {"tier": "nenhuma", "bonus": 0},
        "shield": False,
        "notes": (
            "Aparência: altura média, magro, cabelo branco. Capa simples e bolsa de tecido grosso "
            "com muito pão e queijo.\n"
            "Personalidade: alma aberta; resolve conflitos com palavra e sabe mentir se precisa, "
            "mas usa força contra agressão. Magia de fogo inata — não sabe a fonte.\n"
            "Ideais: trabalhar duro na fazenda; zoar os irmãos; respeitar o pai.\n"
            "Conexões: fazendeiros; órfãos.\n"
            "Pontos fracos: jovem; cresceu na fazenda com irmãos e pai; quase não sabe a vida da cidade."
        ),
    },
]


def main() -> None:
    conn = db.connect(DB_PATH)
    try:
        db.init_db(conn)
        gm = conn.execute("SELECT * FROM users ORDER BY id LIMIT 1").fetchone()
        if gm is None:
            raise SystemExit("Nenhum usuário no banco. Entre com Discord antes.")
        gm_id = int(gm["id"])

        existing = conn.execute("SELECT id FROM tables WHERE name = ?", (TABLE_NAME,)).fetchone()
        if existing:
            table_id = int(existing["id"])
            print(f"Mesa já existe: id={table_id}")
        else:
            table = db.create_table(conn, TABLE_NAME, gm_id)
            table_id = int(table["id"])
            print(f"Mesa criada: id={table_id}")

        for raw in SHEETS:
            sheet = rules.validate(raw)
            derived = rules.derive(sheet)
            name = sheet["name"]
            found = conn.execute(
                """SELECT id FROM characters
                   WHERE table_id = ? AND json_extract(approved_json, '$.name') = ?""",
                (table_id, name),
            ).fetchone()
            payload = json.dumps(sheet, ensure_ascii=False)
            if found:
                db.apply_gm(conn, int(found["id"]), payload)
                character_id = int(found["id"])
                action = "atualizada"
            else:
                character_id = db.insert_character(conn, table_id, gm_id, payload, approved=True)
                action = "criada"
            print(
                f"  {name} {action} (id={character_id}) "
                f"PV={derived['pv']} CA={derived['ca']} PM={derived['pm']}"
            )
    finally:
        conn.close()


if __name__ == "__main__":
    main()
