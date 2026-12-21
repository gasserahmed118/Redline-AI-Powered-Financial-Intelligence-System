import asyncio

from app.config import get_settings
from app.store import store
from app.workflow.orchestrator import Orchestrator


def test_orchestrator_fake_run(monkeypatch):
    get_settings.cache_clear()
    monkeypatch.setenv("MODEL_MODE", "fake")
    get_settings.cache_clear()
    orch = Orchestrator()
    run = asyncio.run(orch.start_run("Assess AAPL risk changes"))
    assert run["status"] == "needs_approval"
    assert run["model_resolved"] == "redline/fake-free"
    assert run["cost_usd"] == 0
    assert any(step["lane"] == "analyst" for step in run["timeline"])
    briefing = store.get_briefing(run["id"])
    assert briefing is not None
    assert len(briefing["claims"]) >= 1
    pending = [a for a in store.list_approvals(pending_only=True) if a["runId"] == run["id"]]
    assert len(pending) == 1
