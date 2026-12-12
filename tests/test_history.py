"""Tests for the SQLite conversation history store."""

from __future__ import annotations

from pathlib import Path

from app.history import HistoryStore


def test_history_round_trip(tmp_path: Path) -> None:
    store = HistoryStore(tmp_path / "history.db")
    session_id = store.create_session()
    assert store.add_message(
        session_id,
        "user",
        "把这张图改成蓝色",
        [{"name": "附件", "url": "/api/v1/files/x/source.png"}],
        [],
    )["ok"]
    assert store.add_message(session_id, "assistant", "编辑完成", [], [{"name": "result.png", "url": "/x.png"}])["ok"]
    sessions = store.list_sessions()
    assert sessions and sessions[0]["id"] == session_id
    assert sessions[0]["title"] == "把这张图改成蓝色"
    session = store.get_session(session_id)
    assert session is not None
    assert len(session["messages"]) == 2
    assert session["messages"][0]["attachments"][0]["name"] == "附件"
    assert store.rename_session(session_id, "蓝色产品图")
    assert store.get_session(session_id)["title"] == "蓝色产品图"
    assert store.delete_session(session_id)
    assert store.get_session(session_id) is None


def test_invalid_session_id_is_rejected(tmp_path: Path) -> None:
    store = HistoryStore(tmp_path / "history.db")
    assert store.get_session("../../etc/passwd") is None
    try:
        store.add_message("bad", "user", "x")
    except ValueError:
        pass
    else:
        raise AssertionError("invalid session id should raise")


def test_undo_last_turn_removes_one_round(tmp_path: Path) -> None:
    store = HistoryStore(tmp_path / "history.db")
    session_id = store.create_session()
    store.add_message(session_id, "user", "第一轮")
    store.add_message(session_id, "assistant", "第一轮结果")
    store.add_message(session_id, "user", "第二轮")
    store.add_message(session_id, "assistant", "第二轮结果")

    result = store.undo_last_turn(session_id)
    assert result["deleted"] == 2
    messages = store.get_session(session_id)["messages"]
    assert [message["text"] for message in messages] == ["第一轮", "第一轮结果"]

    assert store.undo_last_turn(session_id)["deleted"] == 2
    assert store.get_session(session_id)["messages"] == []
    assert store.undo_last_turn(session_id)["deleted"] == 0
