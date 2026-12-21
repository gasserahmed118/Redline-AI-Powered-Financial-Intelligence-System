import pytest
import asyncio
from app.agents.model_router import ModelRouter, is_zero_cost_model
from app.config import Settings
def test_paid_model_rejected_by_pricing():
    assert not is_zero_cost_model({"id":"paid/model","pricing":{"prompt":"0.1","completion":"0"}})
def test_free_model_allowed():
    assert is_zero_cost_model({"id":"vendor/model:free","pricing":{"prompt":"0","completion":"0"}})
def test_router_never_picks_paid_override(monkeypatch):
    monkeypatch.delenv("OPENROUTER_MODEL_PLAN_B", raising=False)
    monkeypatch.delenv("OPENROUTER_MODEL_PLAN_C", raising=False)
    monkeypatch.delenv("OPENROUTER_MODEL_PLAN_D", raising=False)
    monkeypatch.delenv("OPENROUTER_MODEL_PLAN_E", raising=False)
    monkeypatch.delenv("HF_TOKEN", raising=False)
    s = Settings(
        model_mode="live",
        openrouter_api_key="x",
        openrouter_model_plan_a="paid/model",
        openrouter_model_plan_b="",
        openrouter_model_plan_c="",
        openrouter_model_plan_d="",
        openrouter_model_plan_e="",
        hf_token=None,
    )
    r = ModelRouter(s)
    async def fake_probe():
        return [{"id": "paid/model", "pricing": {"prompt": "0.1", "completion": "0"}, "supported_parameters": ["tools", "response_format"]}]
    r.probe_openrouter = fake_probe
    with pytest.raises(ValueError):
        asyncio.run(r.resolve())
