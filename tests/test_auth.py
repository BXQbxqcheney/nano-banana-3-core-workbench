from __future__ import annotations

from pathlib import Path

from app.auth import AuthStore


def _store() -> AuthStore:
    root = Path("tests/.tmp")
    root.mkdir(parents=True, exist_ok=True)
    db = root / "auth_test.db"
    db.unlink(missing_ok=True)
    return AuthStore(db_path=db, startup_ttl=60, session_ttl=600)


def test_startup_token_is_single_use() -> None:
    store = _store()
    token = store.issue_startup()
    assert store.consume_startup(token) is True
    assert store.consume_startup(token) is False


def test_session_csrf_and_revoke() -> None:
    store = _store()
    session, csrf = store.create_session()
    assert store.validate_session(session) is True
    assert store.validate_session(session, require_csrf=True) is False
    assert store.validate_session(session, "wrong", require_csrf=True) is False
    assert store.validate_session(session, csrf, require_csrf=True) is True
    assert store.revoke_session(session) is True
    assert store.validate_session(session) is False


def test_unknown_tokens_rejected() -> None:
    store = _store()
    assert store.consume_startup("") is False
    assert store.consume_startup("nope") is False
    assert store.validate_session("nope") is False
