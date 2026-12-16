"""SQLite: usuários, sessão, mesas, fichas e rolagens."""

from __future__ import annotations

import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY,
  discord_id TEXT NOT NULL UNIQUE,
  username TEXT NOT NULL,
  avatar TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
  token TEXT PRIMARY KEY,
  user_id INTEGER REFERENCES users(id),
  csrf TEXT NOT NULL,
  oauth_state TEXT,
  next_url TEXT,
  flash TEXT,
  expires_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tables (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  gm_user_id INTEGER NOT NULL REFERENCES users(id),
  invite_code TEXT NOT NULL UNIQUE,
  webhook_url TEXT,
  background_file TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS memberships (
  table_id INTEGER NOT NULL REFERENCES tables(id),
  user_id INTEGER NOT NULL REFERENCES users(id),
  role TEXT NOT NULL CHECK (role IN ('gm', 'player')),
  PRIMARY KEY (table_id, user_id)
);

CREATE TABLE IF NOT EXISTS characters (
  id INTEGER PRIMARY KEY,
  table_id INTEGER NOT NULL REFERENCES tables(id),
  owner_user_id INTEGER NOT NULL REFERENCES users(id),
  is_public INTEGER NOT NULL DEFAULT 0,
  approved_json TEXT,
  pending_json TEXT,
  draft_json TEXT,
  review_note TEXT,
  hp INTEGER,
  pending_hp INTEGER,
  pm INTEGER,
  pending_pm INTEGER,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS rolls (
  id INTEGER PRIMARY KEY,
  table_id INTEGER NOT NULL REFERENCES tables(id),
  character_id INTEGER NOT NULL REFERENCES characters(id),
  user_id INTEGER NOT NULL REFERENCES users(id),
  summary TEXT NOT NULL,
  detail TEXT NOT NULL,
  discord_status TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS discord_channels (
  channel_id TEXT PRIMARY KEY,
  guild_id TEXT NOT NULL,
  table_id INTEGER NOT NULL REFERENCES tables(id),
  channel_name TEXT,
  bound_by INTEGER REFERENCES users(id),
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS roll_requests (
  id INTEGER PRIMARY KEY,
  table_id INTEGER NOT NULL REFERENCES tables(id),
  character_id INTEGER NOT NULL REFERENCES characters(id),
  requested_by INTEGER NOT NULL REFERENCES users(id),
  kind TEXT NOT NULL,
  key TEXT NOT NULL,
  attribute TEXT NOT NULL,
  mode TEXT NOT NULL,
  label TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('pending', 'done', 'cancelled')),
  roll_id INTEGER REFERENCES rolls(id),
  created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_memberships_user ON memberships(user_id);
CREATE INDEX IF NOT EXISTS idx_characters_table ON characters(table_id);
CREATE INDEX IF NOT EXISTS idx_rolls_table ON rolls(table_id);
CREATE INDEX IF NOT EXISTS idx_discord_channels_table ON discord_channels(table_id);
CREATE INDEX IF NOT EXISTS idx_roll_requests_table ON roll_requests(table_id);
CREATE INDEX IF NOT EXISTS idx_roll_requests_character ON roll_requests(character_id);
"""


def now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def later() -> str:
    return (datetime.now(timezone.utc) + timedelta(days=60)).replace(microsecond=0).isoformat()


def connect(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    cols = {row[1] for row in conn.execute("PRAGMA table_info(characters)")}
    if "hp" not in cols:
        conn.execute("ALTER TABLE characters ADD COLUMN hp INTEGER")
    if "pending_hp" not in cols:
        conn.execute("ALTER TABLE characters ADD COLUMN pending_hp INTEGER")
    if "pm" not in cols:
        conn.execute("ALTER TABLE characters ADD COLUMN pm INTEGER")
    if "pending_pm" not in cols:
        conn.execute("ALTER TABLE characters ADD COLUMN pending_pm INTEGER")
    conn.commit()


def _as_dict(row: sqlite3.Row | None) -> dict | None:
    if row is None:
        return None
    return {key: row[key] for key in row.keys()}


def _one(cursor: sqlite3.Cursor) -> dict | None:
    return _as_dict(cursor.fetchone())


def _all(cursor: sqlite3.Cursor) -> list[dict]:
    return [dict(item) for item in (_as_dict(row) for row in cursor.fetchall())]


def upsert_discord_user(conn, discord_id: str, username: str, avatar: str | None) -> dict:
    current = _one(conn.execute("SELECT * FROM users WHERE discord_id = ?", (discord_id,)))
    if current:
        conn.execute(
            "UPDATE users SET username = ?, avatar = ? WHERE id = ?",
            (username, avatar, current["id"]),
        )
        conn.commit()
        current["username"] = username
        current["avatar"] = avatar
        return current
    conn.execute(
        "INSERT INTO users (discord_id, username, avatar, created_at) VALUES (?, ?, ?, ?)",
        (discord_id, username, avatar, now()),
    )
    conn.commit()
    return _one(conn.execute("SELECT * FROM users WHERE discord_id = ?", (discord_id,)))


def get_user(conn, user_id: int | None) -> dict | None:
    if not user_id:
        return None
    return _one(conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)))


def get_user_by_discord_id(conn, discord_id: str) -> dict | None:
    return _one(conn.execute("SELECT * FROM users WHERE discord_id = ?", (discord_id,)))


def ensure_discord_user(conn, discord_id: str, username: str | None = None) -> dict:
    current = get_user_by_discord_id(conn, discord_id)
    if current:
        return current
    label = (username or "").strip() or f"discord:{discord_id}"
    return upsert_discord_user(conn, discord_id, label, None)


def create_session(conn, user_id: int | None = None) -> str:
    token = secrets.token_urlsafe(32)
    conn.execute(
        """INSERT INTO sessions (token, user_id, csrf, oauth_state, next_url, flash, expires_at)
           VALUES (?, ?, ?, NULL, NULL, NULL, ?)""",
        (token, user_id, secrets.token_urlsafe(24), later()),
    )
    conn.commit()
    return token


def get_session(conn, token: str) -> dict | None:
    row = _one(conn.execute("SELECT * FROM sessions WHERE token = ?", (token,)))
    if row is None:
        return None
    if row["expires_at"] < now():
        conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
        conn.commit()
        return None
    return row


def touch_session(conn, token: str) -> None:
    conn.execute("UPDATE sessions SET expires_at = ? WHERE token = ?", (later(), token))
    conn.commit()


def set_oauth(conn, token: str, state: str, next_url: str) -> None:
    conn.execute(
        "UPDATE sessions SET oauth_state = ?, next_url = ? WHERE token = ?",
        (state, next_url, token),
    )
    conn.commit()


def rotate_session(conn, old_token: str, user_id: int) -> str:
    conn.execute("DELETE FROM sessions WHERE token = ?", (old_token,))
    conn.commit()
    return create_session(conn, user_id)


def destroy_session(conn, token: str) -> None:
    conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
    conn.commit()


def set_flash(conn, token: str, message: str) -> None:
    conn.execute("UPDATE sessions SET flash = ? WHERE token = ?", (message, token))
    conn.commit()


def pop_flash(conn, token: str) -> str | None:
    row = _one(conn.execute("SELECT flash FROM sessions WHERE token = ?", (token,)))
    if not row or not row["flash"]:
        return None
    conn.execute("UPDATE sessions SET flash = NULL WHERE token = ?", (token,))
    conn.commit()
    return row["flash"]


def create_table(conn, name: str, gm_user_id: int) -> dict:
    code = secrets.token_urlsafe(18)
    conn.execute(
        """INSERT INTO tables (name, gm_user_id, invite_code, webhook_url, background_file, created_at)
           VALUES (?, ?, ?, NULL, NULL, ?)""",
        (name, gm_user_id, code, now()),
    )
    table_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    conn.execute(
        "INSERT INTO memberships (table_id, user_id, role) VALUES (?, ?, 'gm')",
        (table_id, gm_user_id),
    )
    conn.commit()
    return get_table(conn, table_id)


def get_table(conn, table_id: int) -> dict | None:
    return _one(conn.execute("SELECT * FROM tables WHERE id = ?", (table_id,)))


def get_table_by_invite(conn, code: str) -> dict | None:
    return _one(conn.execute("SELECT * FROM tables WHERE invite_code = ?", (code,)))


def update_table(conn, table_id: int, *, name: str, webhook_url: str | None, background_file: str | None) -> None:
    conn.execute(
        "UPDATE tables SET name = ?, webhook_url = ?, background_file = ? WHERE id = ?",
        (name, webhook_url, background_file, table_id),
    )
    conn.commit()


def regenerate_invite(conn, table_id: int) -> str:
    code = secrets.token_urlsafe(18)
    conn.execute("UPDATE tables SET invite_code = ? WHERE id = ?", (code, table_id))
    conn.commit()
    return code


def membership(conn, table_id: int, user_id: int) -> dict | None:
    return _one(
        conn.execute(
            "SELECT * FROM memberships WHERE table_id = ? AND user_id = ?",
            (table_id, user_id),
        )
    )


def join_table(conn, table_id: int, user_id: int) -> None:
    if membership(conn, table_id, user_id):
        return
    conn.execute(
        "INSERT INTO memberships (table_id, user_id, role) VALUES (?, ?, 'player')",
        (table_id, user_id),
    )
    conn.commit()


def tables_for_user(conn, user_id: int) -> list[dict]:
    return _all(
        conn.execute(
            """SELECT t.*, m.role
               FROM tables t
               JOIN memberships m ON m.table_id = t.id
               WHERE m.user_id = ?
               ORDER BY t.id DESC""",
            (user_id,),
        )
    )


def members_of(conn, table_id: int) -> list[dict]:
    return _all(
        conn.execute(
            """SELECT u.id AS user_id, u.username, m.role
               FROM memberships m
               JOIN users u ON u.id = m.user_id
               WHERE m.table_id = ?
               ORDER BY CASE m.role WHEN 'gm' THEN 0 ELSE 1 END, u.username""",
            (table_id,),
        )
    )


def insert_character(conn, table_id: int, owner_id: int, payload: str, *, approved: bool) -> int:
    stamp = now()
    conn.execute(
        """INSERT INTO characters (
             table_id, owner_user_id, is_public, approved_json, pending_json, draft_json,
             review_note, created_at, updated_at
           ) VALUES (?, ?, 0, ?, ?, NULL, NULL, ?, ?)""",
        (table_id, owner_id, payload if approved else None, None if approved else payload, stamp, stamp),
    )
    character_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    conn.commit()
    return int(character_id)


def get_character(conn, character_id: int) -> dict | None:
    return _one(
        conn.execute(
            """SELECT c.*, u.username AS owner_name, u.discord_id AS owner_discord_id
               FROM characters c
               JOIN users u ON u.id = c.owner_user_id
               WHERE c.id = ?""",
            (character_id,),
        )
    )


def characters_of(conn, table_id: int) -> list[dict]:
    return _all(
        conn.execute(
            """SELECT c.*, u.username AS owner_name, u.discord_id AS owner_discord_id
               FROM characters c
               JOIN users u ON u.id = c.owner_user_id
               WHERE c.table_id = ?
               ORDER BY c.id""",
            (table_id,),
        )
    )


def characters_owned_by(conn, user_id: int) -> list[dict]:
    return _all(
        conn.execute(
            """SELECT c.*, u.username AS owner_name, u.discord_id AS owner_discord_id,
                      t.name AS table_name, t.webhook_url
               FROM characters c
               JOIN users u ON u.id = c.owner_user_id
               JOIN tables t ON t.id = c.table_id
               WHERE c.owner_user_id = ?
               ORDER BY c.id""",
            (user_id,),
        )
    )


def set_character_owner(conn, character_id: int, user_id: int) -> None:
    conn.execute(
        "UPDATE characters SET owner_user_id = ?, updated_at = ? WHERE id = ?",
        (user_id, now(), character_id),
    )
    conn.commit()


def save_proposal(conn, character_id: int, payload: str) -> None:
    conn.execute(
        """UPDATE characters
           SET pending_json = ?, draft_json = NULL, review_note = NULL, updated_at = ?
           WHERE id = ?""",
        (payload, now(), character_id),
    )
    conn.commit()


def approve_character(conn, character_id: int) -> None:
    row = get_character(conn, character_id)
    conn.execute(
        """UPDATE characters
           SET approved_json = ?, pending_json = NULL, draft_json = NULL, review_note = NULL, updated_at = ?
           WHERE id = ?""",
        (row["pending_json"], now(), character_id),
    )
    conn.commit()


def reject_character(conn, character_id: int, note: str) -> None:
    conn.execute(
        """UPDATE characters
           SET draft_json = pending_json, pending_json = NULL, review_note = ?, updated_at = ?
           WHERE id = ?""",
        (note, now(), character_id),
    )
    conn.commit()


def apply_gm(conn, character_id: int, payload: str) -> None:
    conn.execute(
        """UPDATE characters
           SET approved_json = ?, pending_json = NULL, draft_json = NULL,
               review_note = ?, updated_at = ?
           WHERE id = ?""",
        (payload, "O mestre editou a ficha.", now(), character_id),
    )
    conn.commit()


def set_public(conn, character_id: int, is_public: bool) -> None:
    conn.execute(
        "UPDATE characters SET is_public = ?, updated_at = ? WHERE id = ?",
        (1 if is_public else 0, now(), character_id),
    )
    conn.commit()


def set_hp(conn, character_id: int, hp: int) -> None:
    conn.execute(
        "UPDATE characters SET hp = ?, pending_hp = NULL, updated_at = ? WHERE id = ?",
        (hp, now(), character_id),
    )
    conn.commit()


def propose_hp(conn, character_id: int, hp: int) -> None:
    conn.execute(
        "UPDATE characters SET pending_hp = ?, updated_at = ? WHERE id = ?",
        (hp, now(), character_id),
    )
    conn.commit()


def approve_hp(conn, character_id: int) -> None:
    row = get_character(conn, character_id)
    if row is None or row["pending_hp"] is None:
        return
    conn.execute(
        "UPDATE characters SET hp = ?, pending_hp = NULL, updated_at = ? WHERE id = ?",
        (row["pending_hp"], now(), character_id),
    )
    conn.commit()


def reject_hp(conn, character_id: int) -> None:
    conn.execute(
        "UPDATE characters SET pending_hp = NULL, updated_at = ? WHERE id = ?",
        (now(), character_id),
    )
    conn.commit()


def clamp_hp(conn, character_id: int, max_hp: int) -> None:
    row = get_character(conn, character_id)
    if row is None or row["hp"] is None:
        return
    capped = max(0, min(int(row["hp"]), max_hp))
    if capped == row["hp"]:
        return
    conn.execute(
        "UPDATE characters SET hp = ?, updated_at = ? WHERE id = ?",
        (capped, now(), character_id),
    )
    conn.commit()


def set_pm(conn, character_id: int, pm: int) -> None:
    conn.execute(
        "UPDATE characters SET pm = ?, pending_pm = NULL, updated_at = ? WHERE id = ?",
        (pm, now(), character_id),
    )
    conn.commit()


def propose_pm(conn, character_id: int, pm: int) -> None:
    conn.execute(
        "UPDATE characters SET pending_pm = ?, updated_at = ? WHERE id = ?",
        (pm, now(), character_id),
    )
    conn.commit()


def reject_pm(conn, character_id: int) -> None:
    conn.execute(
        "UPDATE characters SET pending_pm = NULL, updated_at = ? WHERE id = ?",
        (now(), character_id),
    )
    conn.commit()


def clamp_pm(conn, character_id: int, max_pm: int) -> None:
    row = get_character(conn, character_id)
    if row is None or row["pm"] is None:
        return
    capped = max(0, min(int(row["pm"]), max_pm))
    if capped == row["pm"]:
        return
    conn.execute(
        "UPDATE characters SET pm = ?, updated_at = ? WHERE id = ?",
        (capped, now(), character_id),
    )
    conn.commit()


def add_roll(conn, table_id: int, character_id: int, user_id: int, summary: str, detail: str, discord_status: str) -> int:
    conn.execute(
        """INSERT INTO rolls (table_id, character_id, user_id, summary, detail, discord_status, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (table_id, character_id, user_id, summary, detail, discord_status, now()),
    )
    roll_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    conn.commit()
    return int(roll_id)


def get_roll(conn, roll_id: int) -> dict | None:
    return _one(conn.execute("SELECT * FROM rolls WHERE id = ?", (roll_id,)))


def recent_rolls(conn, table_id: int, limit: int = 20) -> list[dict]:
    return _all(
        conn.execute(
            "SELECT * FROM rolls WHERE table_id = ? ORDER BY id DESC LIMIT ?",
            (table_id, limit),
        )
    )


def cancel_pending_requests(conn, character_id: int) -> None:
    conn.execute(
        "UPDATE roll_requests SET status = 'cancelled' WHERE character_id = ? AND status = 'pending'",
        (character_id,),
    )


def add_roll_request(
    conn,
    *,
    table_id: int,
    character_id: int,
    requested_by: int,
    kind: str,
    key: str,
    attribute: str,
    mode: str,
    label: str,
) -> dict:
    cancel_pending_requests(conn, character_id)
    conn.execute(
        """INSERT INTO roll_requests (
             table_id, character_id, requested_by, kind, key, attribute, mode, label, status, roll_id, created_at
           ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', NULL, ?)""",
        (table_id, character_id, requested_by, kind, key, attribute, mode, label, now()),
    )
    request_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    conn.commit()
    return get_roll_request(conn, int(request_id))


def get_roll_request(conn, request_id: int) -> dict | None:
    return _one(conn.execute("SELECT * FROM roll_requests WHERE id = ?", (request_id,)))


def pending_request_for(conn, character_id: int) -> dict | None:
    return _one(
        conn.execute(
            "SELECT * FROM roll_requests WHERE character_id = ? AND status = 'pending' ORDER BY id DESC LIMIT 1",
            (character_id,),
        )
    )


def pending_requests_for_table(conn, table_id: int) -> list[dict]:
    return _all(
        conn.execute(
            """SELECT rr.*, c.owner_user_id, c.approved_json, c.table_id AS character_table_id,
                      u.username AS owner_name, u.discord_id AS owner_discord_id
               FROM roll_requests rr
               JOIN characters c ON c.id = rr.character_id
               JOIN users u ON u.id = c.owner_user_id
               WHERE rr.table_id = ? AND rr.status = 'pending'
               ORDER BY rr.id""",
            (table_id,),
        )
    )


def pending_requests_for_owner(conn, user_id: int) -> list[dict]:
    return _all(
        conn.execute(
            """SELECT rr.*, c.owner_user_id, c.approved_json, t.name AS table_name
               FROM roll_requests rr
               JOIN characters c ON c.id = rr.character_id
               JOIN tables t ON t.id = rr.table_id
               WHERE c.owner_user_id = ? AND rr.status = 'pending'
               ORDER BY rr.id""",
            (user_id,),
        )
    )


def fulfill_roll_request(conn, request_id: int, roll_id: int) -> None:
    conn.execute(
        "UPDATE roll_requests SET status = 'done', roll_id = ? WHERE id = ? AND status = 'pending'",
        (roll_id, request_id),
    )
    conn.commit()


def cancel_roll_request(conn, request_id: int) -> None:
    conn.execute(
        "UPDATE roll_requests SET status = 'cancelled' WHERE id = ? AND status = 'pending'",
        (request_id,),
    )
    conn.commit()


def get_channel_binding(conn, channel_id: str) -> dict | None:
    if not channel_id:
        return None
    return _one(
        conn.execute(
            """SELECT dc.*, t.name AS table_name
               FROM discord_channels dc
               JOIN tables t ON t.id = dc.table_id
               WHERE dc.channel_id = ?""",
            (channel_id,),
        )
    )


def bind_channel(
    conn,
    *,
    channel_id: str,
    guild_id: str,
    table_id: int,
    channel_name: str | None,
    bound_by: int | None,
) -> dict:
    conn.execute(
        """INSERT INTO discord_channels (channel_id, guild_id, table_id, channel_name, bound_by, created_at)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (channel_id, guild_id, table_id, channel_name, bound_by, now()),
    )
    conn.commit()
    return get_channel_binding(conn, channel_id)


def unbind_channel(conn, channel_id: str) -> None:
    conn.execute("DELETE FROM discord_channels WHERE channel_id = ?", (channel_id,))
    conn.commit()


def channels_for_table(conn, table_id: int) -> list[dict]:
    return _all(
        conn.execute(
            """SELECT * FROM discord_channels
               WHERE table_id = ?
               ORDER BY CASE WHEN channel_name IS NULL OR channel_name = '' THEN 1 ELSE 0 END,
                        channel_name, channel_id""",
            (table_id,),
        )
    )
