"""0.3: /api/health checks the database. 200 when it answers SELECT 1, 503 when it cannot."""
import pytest
from fastapi.testclient import TestClient

from app import main as app_main
from app.main import app


def test_health_reports_database_ok_when_reachable():
    with TestClient(app) as c:
        r = c.get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"
    assert r.json()["database"] == "ok"


class _DeadEngine:
    def connect(self):
        raise RuntimeError("database is down (simulated)")


def test_health_returns_503_when_database_is_unreachable(monkeypatch):
    # Start the app first (its startup runs create_all on the real engine), then break the engine.
    with TestClient(app) as c:
        monkeypatch.setattr(app_main, "engine", _DeadEngine())
        r = c.get("/api/health")
    assert r.status_code == 503
    assert r.json()["database"] == "unreachable"
