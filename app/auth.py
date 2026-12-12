"""Server-side auth store: one-time startup tokens, sessions, CSRF validation.

Cookies are issued by the app; raw tokens are never stored, only SHA-256 hashes.
The store is SQLite-backed so logout/revocation survives a page reload and a
restarted process.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = BASE_DIR / "data" / "app.db"

COOKIE_STARTUP = "nb_startup"
COOKIE_SESSION = "nb_session"
COOKIE_CSRF = "nb_csrf"


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def safe_db_path(path: str | Path | None = None) -> Path:
    resolved = Path(path or DEFAULT_DB_PATH).expanduser().resolve()
    root = BASE_DIR.resolve()
    if resolved != root and root not in resolved.parents:
        raise ValueError("db path must stay inside the project root")
    resolved.parent.mkdir(parents=True, exist_ok=True)
    return resolved


class AuthStore:
    def __init__(
        self,
        db_path: str | Path | None = None,
        startup_ttl: int = 300,
        session_ttl: int = 43200,
    ) -> None:
        self.db_path = safe_db_path(db_path)
        self.startup_ttl = max(60, int(startup_ttl))
        self.session_ttl = max(300, int(session_ttl))
        self._lock = threading.Lock()
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.db_path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA journal_mode=WAL")
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def _init_schema(self) -> None:
        with self._lock, self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS startup_tokens (
                    nonce TEXT PRIMARY KEY,
                    created_at REAL NOT NULL,
                    expires_at REAL NOT NULL,
                    used_at REAL
                );
                CREATE TABLE IF NOT EXISTS auth_sessions (
                    id TEXT PRIMARY KEY,
                    session_hash TEXT NOT NULL UNIQUE,
                    csrf_hash TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    expires_at REAL NOT NULL,
                    revoked_at REAL
                );
                CREATE INDEX IF NOT EXISTS idx_auth_sessions_hash
                    ON auth_sessions(session_hash);
                """
            )

    def issue_startup(self) -> str:
        token = secrets.token_urlsafe(32)
        now = time.time()
        with self._lock, self._connect() as connection:
            connection.execute(
                "INSERT INTO startup_tokens(nonce, created_at, expires_at) VALUES (?, ?, ?)",
                (_hash(token), now, now + self.startup_ttl),
            )
        return token

    def consume_startup(self, token: str) -> bool:
        if not token:
            return False
        now = time.time()
        with self._lock, self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT nonce, expires_at, used_at FROM startup_tokens WHERE nonce = ?",
                (_hash(token),),
            ).fetchone()
            if row is None or row["used_at"] is not None or row["expires_at"] < now:
                connection.rollback()
                return False
            connection.execute(
                "UPDATE startup_tokens SET used_at = ? WHERE nonce = ?",
                (now, row["nonce"]),
            )
            connection.commit()
            return True

    def create_session(self) -> tuple[str, str]:
        session_token = secrets.token_urlsafe(32)
        csrf_token = secrets.token_urlsafe(24)
        now = time.time()
        with self._lock, self._connect() as connection:
            connection.execute(
                """
                INSERT INTO auth_sessions(id, session_hash, csrf_hash, created_at, expires_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    uuid.uuid4().hex,
                    _hash(session_token),
                    _hash(csrf_token),
                    now,
                    now + self.session_ttl,
                ),
            )
        return session_token, csrf_token

    def validate_session(
        self,
        session_token: str,
        csrf_token: str | None = None,
        require_csrf: bool = False,
    ) -> bool:
        if not session_token:
            return False
        now = time.time()
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT session_hash, csrf_hash, expires_at, revoked_at
                FROM auth_sessions WHERE session_hash = ?
                """,
                (_hash(session_token),),
            ).fetchone()
        if row is None or row["revoked_at"] is not None or row["expires_at"] < now:
            return False
        if require_csrf:
            if not csrf_token:
                return False
            if not hmac.compare_digest(row["csrf_hash"], _hash(csrf_token)):
                return False
        return True

    def revoke_session(self, session_token: str) -> bool:
        if not session_token:
            return False
        with self._lock, self._connect() as connection:
            cursor = connection.execute(
                "UPDATE auth_sessions SET revoked_at = ? WHERE session_hash = ? AND revoked_at IS NULL",
                (time.time(), _hash(session_token)),
            )
            return cursor.rowcount > 0

    def cleanup(self) -> int:
        now = time.time()
        with self._lock, self._connect() as connection:
            cursor = connection.execute(
                "DELETE FROM startup_tokens WHERE expires_at < ? OR used_at IS NOT NULL",
                (now - 86400,),
            )
            removed = cursor.rowcount
            cursor = connection.execute(
                "DELETE FROM auth_sessions WHERE expires_at < ? AND (revoked_at IS NOT NULL OR expires_at < ?)",
                (now, now - 7 * 86400),
            )
            removed += cursor.rowcount
            return removed
