from __future__ import annotations

from fastapi.testclient import TestClient

from app.config import AppConfig, ServerConfig
from app.main import create_app


def _client() -> TestClient:
    cfg = AppConfig(server=ServerConfig(host="127.0.0.1", port=8266), providers=[])
    return TestClient(create_app(cfg))


def test_auth_flow_and_stub_requires_csrf() -> None:
    with _client() as client:
        assert client.get("/").status_code == 200
        start = client.post("/api/v1/auth/start")
        assert start.status_code == 200
        csrf = start.json()["csrf_token"]

        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["provider_ready"] is False
        assert health.json()["rate_limit"]["max_concurrency"] == 20

        assert client.get("/api/v1/config").status_code == 200
        assert client.get("/api/v1/keys").status_code == 200

        models = client.get("/api/v1/models")
        assert models.status_code == 200
        assert len(models.json()["models"]) >= 10
        pending = client.post(
            "/api/v1/models/see-through/download", headers={"X-CSRF-Token": csrf}
        )
        assert pending.status_code in (409, 501)
        assert pending.json()["error"]["code"] in ("model_source_missing", "not_implemented")

        # Missing CSRF header must be rejected.
        assert client.post("/api/v1/generate").status_code == 403

        stub = client.post("/api/v1/generate", headers={"X-CSRF-Token": csrf}, json={"prompt": "test"})
        assert stub.status_code == 503
        assert stub.json()["error"]["code"] == "provider_unavailable"

        assert client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf}).status_code == 200
        assert client.get("/api/v1/config").status_code == 401


def test_unauthorized_before_start() -> None:
    with _client() as client:
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/v1/config").status_code == 401


def test_origin_mismatch_rejected() -> None:
    with _client() as client:
        client.get("/")
        start = client.post("/api/v1/auth/start")
        csrf = start.json()["csrf_token"]
        response = client.post(
            "/api/v1/generate",
            headers={"X-CSRF-Token": csrf, "Origin": "http://evil.example"},
        )
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "forbidden"


def test_history_undo_route() -> None:
    with _client() as client:
        client.get("/")
        csrf = client.post("/api/v1/auth/start").json()["csrf_token"]
        headers = {"X-CSRF-Token": csrf}
        session_id = client.post("/api/v1/history", headers=headers, json={}).json()["id"]
        assert client.post(
            f"/api/v1/history/{session_id}/messages",
            headers=headers,
            json={"role": "user", "text": "第一轮"},
        ).status_code == 200
        assert client.post(
            f"/api/v1/history/{session_id}/messages",
            headers=headers,
            json={"role": "assistant", "text": "结果"},
        ).status_code == 200
        undone = client.post(f"/api/v1/history/{session_id}/undo", headers=headers)
        assert undone.status_code == 200
        assert undone.json()["deleted"] == 2
        assert client.get(f"/api/v1/history/{session_id}").json()["messages"] == []
        assert client.post(
            "/api/v1/history/" + "0" * 32 + "/undo", headers=headers
        ).status_code == 404

