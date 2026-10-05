from fastapi.testclient import TestClient

from app.main import app


def test_ready_reports_all_dependency_checks(monkeypatch):
    monkeypatch.setattr("app.main._readiness_database", lambda: None)
    monkeypatch.setattr("app.main._readiness_redis", lambda: None)
    monkeypatch.setattr("app.main._readiness_minio", lambda: None)

    response = TestClient(app).get("/ready")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "components": {"database": "ok", "redis": "ok", "minio": "ok"},
    }


def test_ready_returns_clear_dependency_errors(monkeypatch):
    monkeypatch.setattr("app.main._readiness_database", lambda: None)
    monkeypatch.setattr("app.main._readiness_redis", lambda: (_ for _ in ()).throw(ConnectionError("redis down")))
    monkeypatch.setattr("app.main._readiness_minio", lambda: None)

    response = TestClient(app).get("/ready")

    assert response.status_code == 503
    payload = response.json()["detail"]
    assert payload["status"] == "not_ready"
    assert payload["components"]["redis"] == "ConnectionError: redis down"
    assert payload["errors"] == {"redis": "ConnectionError: redis down"}
