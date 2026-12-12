"""Small SQLite conversation history store for the workbench.

Stores sessions and turn-level messages (user text/attachments and assistant
outputs). All SQL is parameterized; ids are generated server-side hex strings.
"""

from __future__ import annotations

import json
import re
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any

SESSION_ID_RE = re.compile(r"^[0-9a-f]{32}$")
MAX_TEXT = 20_000
MAX_JSON = 200_000


class HistoryStore:
    def __init__(self, db_path: Path) -> None:
        self.path = db_path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init()

    @contextmanager
    def _connect(self):
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def _init(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    text TEXT NOT NULL DEFAULT '',
                    attachments TEXT NOT NULL DEFAULT '[]',
                    outputs TEXT NOT NULL DEFAULT '[]',
                    created_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_messages_session
                    ON messages(session_id, id);
                """
            )

    @staticmethod
    def _valid_session(session_id: str) -> bool:
        return bool(SESSION_ID_RE.match(session_id or ""))

    def create_session(self, title: str = "新对话") -> str:
        session_id = uuid.uuid4().hex
        now = time.time()
        clean_title = (title or "新对话").strip()[:80] or "新对话"
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO sessions(id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
                (session_id, clean_title, now, now),
            )
        return session_id

    def ensure_session(self, session_id: str | None) -> str:
        if session_id and self._valid_session(session_id):
            with self._connect() as connection:
                row = connection.execute("SELECT id FROM sessions WHERE id = ?", (session_id,)).fetchone()
            if row:
                return session_id
        return self.create_session()

    def list_sessions(self, limit: int = 60) -> list[dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT s.id, s.title, s.created_at, s.updated_at,
                       COUNT(m.id) AS message_count,
                       (SELECT text FROM messages WHERE session_id = s.id AND text != ''
                        ORDER BY id DESC LIMIT 1) AS preview
                FROM sessions s LEFT JOIN messages m ON m.session_id = s.id
                GROUP BY s.id HAVING COUNT(m.id) > 0 ORDER BY s.updated_at DESC LIMIT ?
                """,
                (max(1, min(200, limit)),),
            ).fetchall()
        return [dict(row) for row in rows]

    def get_session(self, session_id: str) -> dict[str, Any] | None:
        if not self._valid_session(session_id):
            return None
        with self._connect() as connection:
            session = connection.execute(
                "SELECT id, title, created_at, updated_at FROM sessions WHERE id = ?",
                (session_id,),
            ).fetchone()
            if session is None:
                return None
            rows = connection.execute(
                "SELECT id, role, text, attachments, outputs, created_at FROM messages WHERE session_id = ? ORDER BY id",
                (session_id,),
            ).fetchall()
        messages = []
        for row in rows:
            item = dict(row)
            item["attachments"] = _load_json(item.get("attachments"))
            item["outputs"] = _load_json(item.get("outputs"))
            messages.append(item)
        result = dict(session)
        result["messages"] = messages
        return result

    def add_message(
        self,
        session_id: str,
        role: str,
        text: str = "",
        attachments: list[dict[str, Any]] | None = None,
        outputs: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        if not self._valid_session(session_id):
            raise ValueError("invalid session id")
        if role not in ("user", "assistant", "system"):
            raise ValueError("invalid role")
        clean_text = (text or "")[:MAX_TEXT]
        attachments_json = _dump_json(attachments)
        outputs_json = _dump_json(outputs)
        now = time.time()
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO messages(session_id, role, text, attachments, outputs, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (session_id, role, clean_text, attachments_json, outputs_json, now),
            )
            if role == "user" and clean_text:
                row = connection.execute(
                    "SELECT title FROM sessions WHERE id = ?", (session_id,)
                ).fetchone()
                if row and (row["title"] in ("新对话", "") or row["title"].startswith("新对话")):
                    connection.execute(
                        "UPDATE sessions SET title = ? WHERE id = ?",
                        (clean_text.replace("\n", " ")[:36], session_id),
                    )
            connection.execute("UPDATE sessions SET updated_at = ? WHERE id = ?", (now, session_id))
        return {"ok": True, "session_id": session_id}

    def undo_last_turn(self, session_id: str) -> dict[str, Any]:
        """Remove the last user turn and everything after it (one turn)."""
        if not self._valid_session(session_id):
            return {"deleted": 0}
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT id, role FROM messages WHERE session_id = ? ORDER BY id DESC",
                (session_id,),
            ).fetchall()
            if not rows:
                return {"deleted": 0}
            cutoff = rows[0]["id"]
            deleted = 1
            for row in rows:
                if row["role"] == "user":
                    cutoff = row["id"]
                    break
            cursor = connection.execute(
                "DELETE FROM messages WHERE session_id = ? AND id >= ?",
                (session_id, cutoff),
            )
            deleted = int(cursor.rowcount or 0)
            connection.execute(
                "UPDATE sessions SET updated_at = ? WHERE id = ?",
                (time.time(), session_id),
            )
        return {"deleted": deleted, "session_id": session_id}

    def rename_session(self, session_id: str, title: str) -> bool:
        if not self._valid_session(session_id):
            return False
        clean = (title or "").strip()[:80]
        if not clean:
            return False
        with self._connect() as connection:
            cursor = connection.execute("UPDATE sessions SET title = ? WHERE id = ?", (clean, session_id))
            return cursor.rowcount > 0

    def delete_session(self, session_id: str) -> bool:
        if not self._valid_session(session_id):
            return False
        with self._connect() as connection:
            cursor = connection.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
            connection.execute("DELETE FROM messages WHERE session_id = ?", (session_id,))
            return cursor.rowcount > 0


def _load_json(value: str | None) -> list[dict[str, Any]]:
    try:
        parsed = json.loads(value or "[]")
    except Exception:
        return []
    return parsed if isinstance(parsed, list) else []


def _dump_json(value: list[dict[str, Any]] | None) -> str:
    if not value:
        return "[]"
    clean: list[dict[str, Any]] = []
    for item in value[:80]:
        if not isinstance(item, dict):
            continue
        clean.append({str(key): item[key] for key in item if isinstance(key, str)})
    encoded = json.dumps(clean, ensure_ascii=False)
    if len(encoded) > MAX_JSON:
        return "[]"
    return encoded
