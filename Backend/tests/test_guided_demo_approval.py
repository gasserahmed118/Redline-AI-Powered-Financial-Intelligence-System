"""Guided Demo must stop at human review — never auto-approve."""

from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import create_app
from app.store import store
from app.workflow.orchestrator import Orchestrator


def _fake_client(monkeypatch) -> TestClient:
    get_settings.cache_clear()
    monkeypatch.setenv("MODEL_MODE", "fake")
    # Even if an operator sets DEMO_AUTO_APPROVE, the product path must not auto-approve.
    monkeypatch.setenv("DEMO_AUTO_APPROVE", "true")
    get_settings.cache_clear()
    return TestClient(create_app())


def test_guided_demo_creates_pending_approval_with_no_action(monkeypatch):
    client = _fake_client(monkeypatch)
    actions_before = {a["id"] for a in client.get("/actions").json()}

    response = client.post("/runs", json={"name": "Guided demo"})
    assert response.status_code == 200
    run = response.json()
    assert run["status"] == "needs_approval"

    approvals = client.get("/approvals").json()
    linked = [a for a in approvals if a["runId"] == run["id"]]
    assert len(linked) == 1
    approval = linked[0]
    assert approval["to"] or approval["actionType"] in {"email", "report"}
    assert approval["subject"] or approval["body"] or approval["renderedActionBytes"]

    actions_after = client.get("/actions").json()
    new_actions = [a for a in actions_after if a["id"] not in actions_before]
    # Outbound means actually delivered/sent, not just pending approvals
    outbound = [
        a
        for a in new_actions
        if a.get("delivered") is True
    ]
    assert outbound == []
    assert all(not a.get("delivered") for a in new_actions)
    assert all(a.get("actor") != "Redline (auto-approved)" for a in actions_after)


def test_explicit_approval_creates_action_without_fake_delivery(monkeypatch):
    client = _fake_client(monkeypatch)
    run = client.post("/runs", json={"name": "Guided demo"}).json()
    assert run["status"] == "needs_approval"

    approvals = client.get("/approvals").json()
    approval = next(a for a in approvals if a["runId"] == run["id"])
    actions_before = client.get("/actions").json()

    action = client.post(f"/approvals/{approval['id']}/approve").json()
    assert action["status"] in {"approved", "sent"}
    # Offline/fake SMTP must not claim Delivered.
    assert action.get("delivered") is False
    assert action["status"] != "sent" or action.get("delivered") is True
    # With fake SMTP, expect Approved (not Delivered).
    assert action["status"] == "approved"
    assert action.get("actor") != "Redline (auto-approved)"
    assert "Delivered" not in (action.get("outcome") or "")

    actions_after = client.get("/actions").json()
    assert len(actions_after) == len(actions_before) + 1
    assert any(a["id"] == action["id"] for a in actions_after)

    # Pending queue no longer includes this approval.
    remaining = [a for a in client.get("/approvals").json() if a["id"] == approval["id"]]
    assert remaining == []

    detail = client.get(f"/runs/{run['id']}").json()
    assert detail["status"] == "complete"


def test_reject_creates_no_delivery(monkeypatch):
    client = _fake_client(monkeypatch)
    run = client.post("/runs", json={"name": "Guided demo"}).json()
    approval = next(a for a in client.get("/approvals").json() if a["runId"] == run["id"])

    rejected = client.post(
        f"/approvals/{approval['id']}/reject",
        json={"reason": "Needs corrected numbers"},
    ).json()
    assert rejected["status"] == "rejected"
    assert rejected.get("delivered") is False
    assert "Delivered" not in (rejected.get("outcome") or "")

    actions = client.get("/actions").json()
    match = next(a for a in actions if a["id"] == rejected["id"])
    assert match["status"] == "rejected"
    assert match.get("delivered") is False


def test_report_links_to_review_via_pending_approval(monkeypatch):
    """Report is ready and a pending approval points at it for Continue to Review."""
    client = _fake_client(monkeypatch)
    run = client.post("/runs", json={"name": "Guided demo"}).json()
    briefing = client.get(f"/runs/{run['id']}/briefing").json()
    assert briefing["runId"] == run["id"]
    assert len(briefing["claims"]) >= 1

    approvals = client.get("/approvals").json()
    linked = [a for a in approvals if a["runId"] == run["id"]]
    assert len(linked) == 1
    # Frontend Continue to Review navigates to /review; API proves the link exists.
    assert linked[0]["runId"] == briefing["runId"]
    assert linked[0].get("runName") or linked[0].get("title")


def test_orchestrator_fake_run_stops_for_human_review(monkeypatch):
    get_settings.cache_clear()
    monkeypatch.setenv("MODEL_MODE", "fake")
    monkeypatch.setenv("DEMO_AUTO_APPROVE", "true")
    get_settings.cache_clear()

    actions_before = {a["id"] for a in store.list_actions()}
    orch = Orchestrator()
    run = asyncio.run(orch.start_run("Guided demo"))
    assert run["status"] == "needs_approval"
    assert run["model_resolved"] == "redline/fake-free"
    assert run["cost_usd"] == 0
    assert any(step["lane"] == "analyst" for step in run["timeline"])

    briefing = store.get_briefing(run["id"])
    assert briefing is not None
    assert len(briefing["claims"]) >= 1

    pending = [a for a in store.list_approvals(pending_only=True) if a["runId"] == run["id"]]
    assert len(pending) == 1
    assert pending[0]["status"] == "pending"

    new_actions = [a for a in store.list_actions() if a["id"] not in actions_before]
    # Outbound means actually delivered/sent, not just pending approvals
    outbound = [
        a
        for a in new_actions
        if a.get("delivered") is True
    ]
    assert outbound == []
    assert all(not a.get("delivered") for a in new_actions)
