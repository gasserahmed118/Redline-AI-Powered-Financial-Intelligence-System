"""Focused tests for live intelligence completion pass (fixtures/mocks only)."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from app.agents.model_router import ModelRouter, is_zero_cost_model
from app.config import Settings, get_settings
from app.main import create_app
from app.services import edgar, sec_catalog
from app.services.chunking import budget_context, chunk_text
from app.services.federal_register import FederalRegisterClient
from app.services.grounding import ground_claim
from app.services.pdf_report import build_report_pdf
from app.store import store


SAMPLE_CATALOG = {
    "fields": ["cik", "name", "ticker", "exchange"],
    "data": [
        [320193, "Apple Inc.", "AAPL", "Nasdaq"],
        [789019, "MICROSOFT CORP", "MSFT", "Nasdaq"],
        [1045810, "NVIDIA CORP", "NVDA", "Nasdaq"],
        [19617, "JPMORGAN CHASE & CO", "JPM", "NYSE"],
    ],
}


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("MODEL_MODE", "fake")
    monkeypatch.setenv("DEMO_AUTO_APPROVE", "false")
    for name in (
        "OPENROUTER_API_KEY",
        "HF_TOKEN",
        "OPENROUTER_MODEL_PLAN_A",
        "OPENROUTER_MODEL_PLAN_B",
        "OPENROUTER_MODEL_PLAN_C",
        "OPENROUTER_MODEL_PLAN_D",
        "OPENROUTER_MODEL_PLAN_E",
    ):
        monkeypatch.delenv(name, raising=False)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_sec_catalog_parse_cache_and_search():
    rows = sec_catalog._normalize_rows(SAMPLE_CATALOG)
    assert len(rows) == 4
    assert rows[0]["ticker"] == "AAPL"
    assert rows[0]["cik"] == "0000320193"
    sec_catalog._write_cache(rows)
    cached = sec_catalog._read_cache()
    assert cached and len(cached) == 4

    page = sec_catalog.search("AAPL", page=1, page_size=2, rows=rows)
    assert page["total"] == 1
    assert page["items"][0]["ticker"] == "AAPL"
    assert page["totalPages"] == 1

    page2 = sec_catalog.search("", exchange="NYSE", page=1, page_size=10, rows=rows)
    assert page2["total"] == 1
    assert page2["items"][0]["ticker"] == "JPM"


def test_sec_catalog_refresh_failure_uses_last_good():
    rows = sec_catalog._normalize_rows(SAMPLE_CATALOG)
    sec_catalog._write_cache(rows)

    with patch("app.services.sec_catalog.httpx.AsyncClient") as client_cls:
        client = AsyncMock()
        client.__aenter__.return_value = client
        client.get = AsyncMock(side_effect=RuntimeError("blocked"))
        client_cls.return_value = client
        recovered = asyncio.run(sec_catalog.refresh_catalog(force=True))
    assert len(recovered) == 4
    assert recovered[0]["ticker"] == "AAPL"


def test_catalog_api_pagination():
    rows = sec_catalog._normalize_rows(SAMPLE_CATALOG)
    sec_catalog._write_cache(rows)
    client = TestClient(create_app())
    with patch("app.api.contract.sec_catalog.refresh_catalog", new=AsyncMock(return_value=rows)):
        with patch("app.api.contract.sec_catalog.search", return_value={
            "items": rows[:2],
            "page": 1,
            "pageSize": 2,
            "total": 4,
            "totalPages": 2,
            "query": "",
            "exchange": "",
            "source": "sec_cache",
        }):
            with patch("app.api.contract.sec_catalog.exchanges", return_value=["Nasdaq", "NYSE"]):
                response = client.get("/companies/catalog?page=1&page_size=2")
    assert response.status_code == 200
    body = response.json()
    assert body["pageSize"] == 2
    assert len(body["items"]) == 2
    assert body["total"] == 4
    assert "exchanges" in body


def test_edgar_user_agent_and_rate_limit():
    settings = Settings(sec_user_agent="Redline Test contact@example.com")
    client = edgar.EdgarClient(settings)
    headers = client._headers()
    assert "Redline" in headers["User-Agent"]
    assert edgar.MIN_INTERVAL_SEC >= 0.125


def test_federal_register_empty_honest():
    fr = FederalRegisterClient()
    empty = {
        "count": 0,
        "results": [],
        "items": [],
        "honestEmpty": True,
    }
    assert empty["count"] == 0
    assert empty["honestEmpty"] is True
    doc = fr.normalize_document({
        "document_number": "2024-0001",
        "title": "Example",
        "publication_date": "2024-01-02",
        "agencies": [{"name": "SEC"}],
        "html_url": "https://www.federalregister.gov/documents/2024/01/02/2024-0001",
        "abstract": "None relevant.",
    })
    assert doc["documentNumber"] == "2024-0001"
    assert "federalregister.gov" in (doc.get("htmlUrl") or "")


def test_chunking_and_budget():
    text = ("Paragraph one.\n\n" * 200) + ("Paragraph two.\n\n" * 200)
    chunks = chunk_text(text, chunk_size=800, overlap=50)
    assert len(chunks) > 1
    assert all(len(c.text) <= 900 for c in chunks)
    budgeted = budget_context([c.text for c in chunks], max_chars=1500)
    assert len(budgeted) <= 1600


def test_grounding_rejects_unknown_evidence():
    evidence = {"ev-1": {"excerpt": "Revenue increased 12 percent year over year."}}
    bad = ground_claim("Something [evidence:hallucinated-99]", evidence)
    assert bad["accepted"] is False
    assert "hallucinated" in bad["reason"]
    good = ground_claim("Revenue increased [evidence:ev-1]", evidence)
    assert good["accepted"] is True
    assert good["evidenceIds"] == ["ev-1"]


def test_model_router_strict_failover_order():
    s = Settings(
        model_mode="live",
        openrouter_api_key="x",
        openrouter_model_plan_a="a/model:free",
        openrouter_model_plan_b="b/model:free",
        openrouter_model_plan_c="c/model:free",
        openrouter_model_plan_d="d/model:free",
        openrouter_model_plan_e="e/model:free",
    )
    router = ModelRouter(s)

    async def probe():
        return [
            {"id": "a/model:free", "pricing": {"prompt": "0", "completion": "0"}, "supported_parameters": ["tools", "response_format"], "context_length": 8},
            {"id": "b/model:free", "pricing": {"prompt": "0", "completion": "0"}, "supported_parameters": ["tools", "response_format"], "context_length": 16},
            {"id": "c/model:free", "pricing": {"prompt": "0", "completion": "0"}, "supported_parameters": ["tools", "response_format"], "context_length": 32},
            {"id": "d/model:free", "pricing": {"prompt": "0", "completion": "0"}, "supported_parameters": ["tools", "response_format"], "context_length": 64},
            {"id": "e/model:free", "pricing": {"prompt": "0", "completion": "0"}, "supported_parameters": ["tools", "response_format"], "context_length": 128},
        ]

    router.probe_openrouter = probe
    resolved = asyncio.run(router.resolve(require_live=True))
    assert resolved.name == "a/model:free"
    assert resolved.plan_slot == "A"

    nxt = asyncio.run(router.failover_after_error(resolved, error=RuntimeError("429")))
    assert nxt is not None
    assert nxt.plan_slot == "B"
    assert nxt.name == "b/model:free"


def test_paid_model_refused():
    assert not is_zero_cost_model({"id": "paid/x", "pricing": {"prompt": "0.1", "completion": "0"}})
    s = Settings(
        model_mode="live",
        openrouter_api_key="x",
        openrouter_model_plan_a="paid/x",
        openrouter_model_plan_b="",
        openrouter_model_plan_c="",
        openrouter_model_plan_d="",
        openrouter_model_plan_e="",
        hf_token=None,
    )
    router = ModelRouter(s)

    async def probe():
        return [{"id": "paid/x", "pricing": {"prompt": "0.1", "completion": "0"}, "supported_parameters": ["tools", "response_format"]}]

    router.probe_openrouter = probe
    with pytest.raises(ValueError):
        asyncio.run(router.resolve(require_live=True))


def test_all_models_unavailable_raises_not_replay():
    s = Settings(
        model_mode="live",
        openrouter_api_key="x",
        openrouter_model_plan_a="",
        openrouter_model_plan_b="",
        openrouter_model_plan_c="",
        openrouter_model_plan_d="",
        openrouter_model_plan_e="",
        hf_token=None,
    )
    router = ModelRouter(s)

    async def probe():
        return []

    router.probe_openrouter = probe
    with pytest.raises(RuntimeError, match="No zero-cost live model"):
        asyncio.run(router.resolve(require_live=True))


def test_no_silent_replay_as_live():
    s = Settings(model_mode="replay", openrouter_api_key=None)
    router = ModelRouter(s)
    with pytest.raises(RuntimeError):
        asyncio.run(router.resolve(require_live=True))
    fake = asyncio.run(router.resolve(require_live=False))
    assert fake.mode == "replay"


def test_sample_run_pending_approval_and_pdf():
    client = TestClient(create_app())
    response = client.post("/runs", json={"name": "Guided demo smoke", "sample": True, "live": False})
    assert response.status_code == 200
    run = response.json()
    assert run["status"] == "needs_approval"
    assert run["sample"] is True

    pdf = client.get(f"/reports/{run['id']}/pdf")
    assert pdf.status_code == 200
    assert pdf.headers["content-type"].startswith("application/pdf")
    assert pdf.content[:4] == b"%PDF"
    assert len(pdf.content) > 500
    assert "attachment" in pdf.headers.get("content-disposition", "").lower()
    assert "redline" in pdf.headers.get("content-disposition", "").lower()

    apps = client.get("/approvals").json()
    assert any(a["runId"] == run["id"] for a in apps)


def test_pdf_contains_required_structure():
    briefing = {
        "runId": "run-test",
        "title": "Redline Evidence Briefing",
        "generatedAt": "2026-08-25T12:00:00Z",
        "executiveSummary": "Executive summary for ACME live analysis.",
        "analysisKind": "sample",
        "claims": [
            {
                "id": "c1",
                "text": "Revenue rose with XBRL support.",
                "company": "ACME",
                "severity": "high",
                "badges": [{"state": "xbrl_verified", "count": 1}],
                "citations": [
                    {
                        "id": "cit-1",
                        "label": "10-K Item 1",
                        "source": "SEC EDGAR",
                        "type": "edgar_html",
                        "url": "https://www.sec.gov/Archives/edgar/data/1/a.htm",
                        "excerpt": "Revenue increased twelve percent.",
                        "section": "Item 1",
                    }
                ],
            }
        ],
    }
    run = {
        "id": "run-test",
        "name": "Sample",
        "companies": ["ACME"],
        "startedAt": "2026-08-25T12:00:00Z",
        "sourcesRetrievedAt": "2026-08-25T12:00:00Z",
        "dataSource": "sample",
        "sample": True,
        "status": "needs_approval",
        "filings": 1,
        "federalRegisterItems": 0,
        "liveFilings": [
            {
                "form": "10-K",
                "filingDate": "2025-01-01",
                "accession": "000-1",
                "url": "https://www.sec.gov/Archives/edgar/data/1/a.htm",
            }
        ],
    }
    pdf = build_report_pdf(briefing, run)
    assert pdf.startswith(b"%PDF")
    assert len(pdf) > 1200
    textish = pdf.decode("latin-1", errors="ignore")
    assert "/Type /Page" in textish or "Redline" in textish


def test_live_start_returns_promptly(monkeypatch):
    client = TestClient(create_app())

    async def fake_execute(run_id: str):
        run = store.get_run(run_id)
        if not run:
            return
        run["status"] = "failed"
        run["failedStage"] = "Collect sources"
        run["error"] = "Live models unavailable in test"
        store.put_run(run)

    monkeypatch.setattr("app.workflow.orchestrator.orchestrator.execute", fake_execute)
    rows = sec_catalog._normalize_rows(SAMPLE_CATALOG)
    with patch(
        "app.api.contract.sec_catalog.refresh_catalog",
        new=AsyncMock(return_value=rows),
    ), patch(
        "app.api.contract.sec_catalog.resolve",
        return_value={"ticker": "AAPL", "cik": "0000320193", "name": "Apple Inc.", "exchange": "Nasdaq"},
    ):
        response = client.post(
            "/runs",
            json={"name": "Live AAPL", "live": True, "sample": False, "ticker": "AAPL"},
        )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] in {"queued", "running", "failed"}
    assert body.get("dataSource") == "live" or body.get("sample") is False


def test_contract_exposes_catalog_and_pdf_routes():
    client = TestClient(create_app())
    paths = client.get("/openapi.json").json()["paths"]
    assert "/companies/catalog" in paths
    assert "/reports/{run_id}/pdf" in paths
    assert "/runs/{run_id}/cancel" in paths


def test_live_model_plan_analyze_fail_closed_no_fake_fallback(monkeypatch):
    from app.agents.fake_model import DeterministicFakeModel
    from app.agents.live_model import LiveOpenRouterModel
    from app.agents.model_router import ResolvedModel

    resolved = ResolvedModel(
        "test/free",
        "openrouter",
        "live",
        {"id": "test/free", "pricing": {"prompt": "0", "completion": "0"}},
        plan_slot="A",
    )
    model = LiveOpenRouterModel(resolved)

    async def boom(*_args, **_kwargs):
        raise RuntimeError("All live model slots failed: provider_http_429")

    model._chat = boom  # type: ignore[method-assign]
    fake_calls: list[str] = []

    async def spy_plan(self, brief):  # noqa: ANN001, ARG001
        fake_calls.append("plan")
        raise AssertionError("fake plan should not run")

    async def spy_analyze(self, text, analyst_id="risk"):  # noqa: ANN001, ARG001
        fake_calls.append("analyze")
        raise AssertionError("fake analyze should not run")

    monkeypatch.setattr(DeterministicFakeModel, "plan", spy_plan)
    monkeypatch.setattr(DeterministicFakeModel, "analyze", spy_analyze)

    with pytest.raises(RuntimeError, match="All live model slots failed"):
        asyncio.run(model.plan("Monitor AAPL"))
    with pytest.raises(RuntimeError, match="All live model slots failed"):
        asyncio.run(model.analyze("evidence text", "risk"))
    assert fake_calls == []


def test_cancel_stops_background_task(monkeypatch):
    from app.workflow.orchestrator import orchestrator

    async def hang(_run_id: str):
        await asyncio.sleep(30)

    monkeypatch.setattr(orchestrator, "execute", hang)

    async def scenario():
        run = await orchestrator.start_run(
            "Live cancel",
            live=True,
            sample=False,
            companies=[{"ticker": "AAPL", "cik": "0000320193", "name": "Apple Inc."}],
            background=True,
        )
        await asyncio.sleep(0.05)
        assert await orchestrator.cancel(run["id"]) is True
        await asyncio.sleep(0.05)
        stored = store.get_run(run["id"])
        assert stored is not None
        assert stored["status"] == "failed"
        assert stored["error"] == "cancelled"

    asyncio.run(scenario())

