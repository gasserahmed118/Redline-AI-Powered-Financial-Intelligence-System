"""API contract smoke tests against in-process FastAPI app (no live network)."""

from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import create_app


def test_health_and_dashboard(monkeypatch):
    get_settings.cache_clear()
    monkeypatch.setenv("MODEL_MODE", "fake")
    get_settings.cache_clear()
    client = TestClient(create_app())
    assert client.get("/health").json()["status"] == "ok"
    dash = client.get("/dashboard").json()
    assert "watchlistCount" in dash
    assert len(client.get("/watchlist").json()) >= 1


def test_create_run_offline(monkeypatch):
    get_settings.cache_clear()
    monkeypatch.setenv("MODEL_MODE", "fake")
    get_settings.cache_clear()
    client = TestClient(create_app())
    response = client.post("/runs", json={"name": "Contract test run"})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "needs_approval"
    assert body["cost_usd"] == 0 if "cost_usd" in body else True
    detail = client.get(f"/runs/{body['id']}").json()
    assert len(detail["timeline"]) >= 8
    lanes = {step["lane"] for step in detail["timeline"]}
    assert "analyst" in lanes
    briefing = client.get(f"/runs/{body['id']}/briefing").json()
    assert len(briefing["claims"]) >= 1
    for claim in briefing["claims"]:
        assert claim["badges"]
        assert claim["badges"][0]["state"] in {
            "xbrl_verified",
            "inline_xbrl_verified",
            "source_supported",
            "unverified",
            "conflicting",
        }
    approvals = [a for a in client.get("/approvals").json() if a["runId"] == body["id"]]
    assert len(approvals) == 1
