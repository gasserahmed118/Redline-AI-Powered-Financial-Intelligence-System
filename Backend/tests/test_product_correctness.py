"""Product-correctness regressions: evidence integrity, tasks, metrics, PDF."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.services.kpi import build_kpi_rows
from app.services.pdf_report import build_report_pdf, pdf_contains_forbidden, pdf_page_count
from app.services.source_ref import (
    assert_run_cik_matches_sources,
    build_source_ref,
    claim_has_foreign_identity,
    clean_excerpt,
    classify_security_type,
    dedupe_findings,
    pad_cik,
    section_label_matches_excerpt,
)
from app.store import AppStore
from app.workflow.orchestrator import Orchestrator


def test_cross_company_cik_accession_contamination_fails():
    with pytest.raises(RuntimeError, match="does not belong"):
        assert_run_cik_matches_sources(
            {"0002092897"},
            [{"cik": "0000320193", "accession": "0000320193-25-000001"}],
        )
    with pytest.raises(RuntimeError, match="belongs to CIK"):
        assert_run_cik_matches_sources(
            {"0002092897"},
            [{"cik": "0002092897", "accession": "0000320193-25-000001"}],
        )
    assert_run_cik_matches_sources(
        {"0002092897"},
        [{"cik": "0002092897", "accession": "0002092897-26-000001"}],
    )
    # Filing-agent accession prefixes (e.g. 0001193125) are not the registrant.
    assert_run_cik_matches_sources(
        {"0002092897"},
        [{"cik": "0002092897", "accession": "0001193125-26-346822"}],
    )


def test_source_section_mismatch_rejected():
    assert not section_label_matches_excerpt(
        "Item 1A",
        "Item 2. Management's Discussion and Analysis of Financial Condition.",
    )
    with pytest.raises(ValueError, match="does not match"):
        build_source_ref(
            cik="0000320193",
            accession="0000320193-25-000079",
            form="10-K",
            filing_date="2025-10-31",
            direct_url="https://www.sec.gov/Archives/edgar/data/320193/000032019325000079/aapl-20250927.htm",
            section="Item 1A",
            excerpt="Item 2. Management's Discussion and Analysis of Financial Condition and Results.",
        )


def test_direct_filing_urls_required():
    with pytest.raises(ValueError, match="direct primary-document URL"):
        build_source_ref(
            cik="0000320193",
            accession="0000320193-25-000079",
            direct_url="https://www.sec.gov/",
            section="Item 1A",
            excerpt="Item 1A. Risk Factors. Supply chain may be affected by export controls.",
        )
    ref = build_source_ref(
        cik="0000320193",
        accession="0000320193-25-000079",
        form="10-K",
        filing_date="2025-10-31",
        direct_url="https://www.sec.gov/Archives/edgar/data/320193/000032019325000079/aapl-20250927.htm",
        section="Item 1A",
        excerpt="Item 1A. Risk Factors. Our operations depend on a global supply chain.",
    )
    assert "Archives/edgar/data" in ref["directUrl"]
    assert ref["cik"] == "0000320193"


def test_excerpts_not_truncated_mid_sentence():
    text = (
        "Item 1A. Risk Factors. The company depends on a limited number of suppliers. "
        "Export controls may restrict the sale of certain products in key markets. "
        "Additional language continues well past a typical excerpt budget so the helper must stop on a sentence."
    )
    excerpt = clean_excerpt(text, max_chars=180)
    assert excerpt.endswith(".")
    assert "markets." in excerpt
    assert "well past" not in excerpt


def test_duplicate_findings_removed():
    class Finding:
        def __init__(self, claim: str):
            self.claim = claim

    items = [
        Finding("Item 1A expands export-control language."),
        Finding("Item 1A expands export-control language."),
        Finding("Revenue was 94.9 billion."),
    ]
    out = dedupe_findings(items)
    assert len(out) == 2


def test_federal_register_zero_result_is_not_a_finding():
    orch = Orchestrator()
    briefing = orch._build_briefing(
        "run-fr",
        [],
        {
            "tickers": ["AACIW"],
            "companies": [{"ticker": "AACIW", "cik": "0002092897", "name": "Armada Acquisition Corp. III"}],
            "coverage": {"federalRegister": {"status": "empty"}},
            "kpi_rows": [],
            "risk_deltas": [],
            "material_events": [],
        },
        analysis_type="regulatory_watch",
    )
    assert briefing["claims"] == []
    assert "coverage metadata" in briefing["executiveSummary"].lower() or "no relevant notices" in briefing["executiveSummary"].lower()
    assert not any("no federal register" in (c.get("text") or "").lower() for c in briefing["claims"])


def test_foreign_apple_identity_rejected_for_aaci():
    assert claim_has_foreign_identity(
        "Apple 10-K accession 0000320193-25-000001",
        allowed_tickers={"AACIW"},
        allowed_ciks={"0002092897"},
        allowed_names={"Armada Acquisition Corp. III"},
    )
    assert claim_has_foreign_identity(
        "AACTW IPO units",
        allowed_tickers={"AACIW"},
        allowed_ciks={"0002092897"},
    )
    assert not claim_has_foreign_identity(
        "Armada disclosed an 8-K item.",
        allowed_tickers={"AACIW"},
        allowed_ciks={"0002092897"},
        allowed_names={"Armada Acquisition Corp. III"},
    )


def test_xbrl_kpi_preserves_units_and_does_not_invent():
    rows = build_kpi_rows(
        [
            {"concept": "Revenues", "value": 100, "unit": "USD", "end": "2025-09-27", "form": "10-K", "accn": "a", "fp": "FY", "fy": 2025},
            {"concept": "Revenues", "value": 80, "unit": "USD", "end": "2024-09-28", "form": "10-K", "accn": "b", "fp": "FY", "fy": 2024},
        ]
    )
    revenue = next(r for r in rows if r["metric"] == "Revenue")
    assert revenue["currentValue"] == 100
    assert revenue["priorValue"] == 80
    assert revenue["unit"] == "USD"
    assert revenue["delta"] == 20
    empty = build_kpi_rows([{"concept": "UnknownTag", "value": 1, "unit": "USD", "end": "2025-01-01"}])
    assert empty == []


def test_kpi_equal_duration_prior_comparable_fail_closed():
    from app.services.kpi import format_financial

    assert format_financial(364357000000, "USD") == "$364.4B"
    assert format_financial(6.88, "USD/shares", metric="EPS (diluted)") == "$6.88/share"
    facts = [
        {
            "concept": "Revenues",
            "value": 300,
            "unit": "USD",
            "start": "2024-09-29",
            "end": "2025-06-28",
            "fp": "Q3",
            "fy": 2025,
            "accn": "cur9",
            "form": "10-Q",
        },
        {
            "concept": "Revenues",
            "value": 200,
            "unit": "USD",
            "start": "2024-09-29",
            "end": "2025-03-29",
            "fp": "Q2",
            "fy": 2025,
            "accn": "six",
            "form": "10-Q",
        },
        {
            "concept": "Revenues",
            "value": 280,
            "unit": "USD",
            "start": "2023-10-01",
            "end": "2024-06-29",
            "fp": "Q3",
            "fy": 2024,
            "accn": "prior9",
            "form": "10-Q",
        },
    ]
    rows = build_kpi_rows(facts, comparison_mode="prior_comparable")
    nine = next(r for r in rows if r["durationBucket"] == "nine_month")
    assert nine["comparable"] is True
    assert nine["priorAccession"] == "prior9"
    assert nine["currentDurationDays"] == nine["priorDurationDays"] or abs(
        (nine["currentDurationDays"] or 0) - (nine["priorDurationDays"] or 0)
    ) <= 20
    assert nine["currentFp"] == nine["priorFp"] == "Q3"
    mismatched = build_kpi_rows(
        [
            {
                "concept": "Revenues",
                "value": 300,
                "unit": "USD",
                "start": "2024-09-29",
                "end": "2025-06-28",
                "fp": "Q3",
                "fy": 2025,
                "accn": "cur9",
            },
            {
                "concept": "Revenues",
                "value": 200,
                "unit": "USD",
                "start": "2024-09-29",
                "end": "2025-03-29",
                "fp": "Q2",
                "fy": 2025,
                "accn": "six",
            },
        ],
        comparison_mode="prior_comparable",
    )
    row = mismatched[0]
    assert row["comparable"] is False
    assert row["priorValue"] is None


def test_earnings_sample_report_excludes_item_1a(monkeypatch):
    from app.config import get_settings

    get_settings.cache_clear()
    monkeypatch.setenv("MODEL_MODE", "fake")
    get_settings.cache_clear()
    client = TestClient(create_app())
    run = client.post(
        "/runs",
        json={
            "name": "Earnings isolation",
            "sample": True,
            "live": False,
            "analysis_type": "earnings_kpi",
            "comparison_period": "prior_comparable",
        },
    ).json()
    briefing = client.get(f"/runs/{run['id']}/briefing").json()
    blob = json.dumps(briefing).lower()
    assert briefing["analysisType"] == "earnings_kpi"
    assert "item 1a" not in blob
    approvals = [a for a in client.get("/approvals").json() if a["runId"] == run["id"]]
    assert approvals[0]["to"] == []
    assert approvals[0]["actionType"] == "report"
    recs = approvals[0].get("recipientRecommendations") or {}
    assert recs.get("autoSelected") is False
    assert all(not m.get("selected") for m in recs.get("matches") or [])


def test_conflicts_block_approval_until_resolved(monkeypatch):
    from app.config import get_settings
    from app.store import store

    get_settings.cache_clear()
    monkeypatch.setenv("MODEL_MODE", "fake")
    get_settings.cache_clear()
    client = TestClient(create_app())
    run = client.post("/runs", json={"name": "Guided demo", "sample": True, "live": False}).json()
    store.update_run(run["id"], conflicts=1)
    approval = next(a for a in client.get("/approvals").json() if a["runId"] == run["id"])
    assert approval["to"] == []
    blocked = client.post(f"/approvals/{approval['id']}/approve")
    assert blocked.status_code == 400
    resolved = client.post(
        f"/approvals/{approval['id']}/resolve-conflicts",
        json={"note": "Checked primary source"},
    )
    assert resolved.status_code == 200
    ok = client.post(f"/approvals/{approval['id']}/approve")
    assert ok.status_code == 200
    assert ok.json()["delivered"] is False
    assert ok.json().get("recipients") in (None, [])


def test_live_sample_metrics_separated():
    import asyncio
    from app.db_store import store as db_store
    from app.config import get_settings
    
    get_settings.cache_clear()
    
    async def setup():
        await db_store._ensure_initialized()
        from fastapi.testclient import TestClient
        from app.main import create_app
        client = TestClient(create_app())
        
        # Get initial dashboard state
        initial_dash = await db_store.dashboard()
        initial_live = initial_dash["verifiedClaimsLive"]
        initial_sample = initial_dash["verifiedClaimsSample"]
        initial_live_runs = initial_dash["liveRuns"]
        initial_sample_runs = initial_dash["sampleRuns"]
        
        # Create live run
        live_run = client.post("/runs", json={
            "name": "Live",
            "sample": False,
            "live": True,
            "ticker": "AAPL"
        }).json()
        
        # Create sample run  
        sample_run = client.post("/runs", json={
            "name": "Sample",
            "sample": True,
            "live": False,
            "ticker": "AAPL"
        }).json()
        
        # Add briefings with claims - each claim counts as 1 verified claim
        await db_store.put_briefing(
            live_run["id"],
            {"claims": [{"badges": [{"state": "xbrl_verified", "count": 2}]}]},
        )
        await db_store.put_briefing(
            sample_run["id"],
            {"claims": [{"badges": [{"state": "source_supported", "count": 5}]}]},
        )
        
        dash = await db_store.dashboard()
        return dash, initial_dash["verifiedClaimsLive"], initial_dash["verifiedClaimsSample"], initial_dash["liveRuns"], initial_dash["sampleRuns"]
    
    dash, init_live, init_sample, init_live_runs, init_sample_runs = asyncio.run(setup())
    # Each claim with a verified badge counts as 1, regardless of badge count
    assert dash["verifiedClaimsLive"] == init_live + 1
    assert dash["verifiedClaimsSample"] == init_sample + 1
    assert dash["liveRuns"] == init_live_runs + 1
    assert dash["sampleRuns"] == init_sample_runs + 1


def test_task_api_contract(monkeypatch):
    from app.config import get_settings

    get_settings.cache_clear()
    monkeypatch.setenv("MODEL_MODE", "fake")
    get_settings.cache_clear()
    client = TestClient(create_app())
    body = client.get("/analysis-tasks").json()
    ids = [item["id"] for item in body["items"]]
    assert ids == [
        "earnings_kpi",
        "risk_factor_changes",
        "material_events",
        "regulatory_watch",
        "executive_brief",
    ]
    run = client.post(
        "/runs",
        json={
            "name": "Task contract",
            "sample": True,
            "live": False,
            "analysis_type": "earnings_kpi",
            "comparison_period": "prior_period",
        },
    )
    assert run.status_code == 200
    payload = run.json()
    assert payload["analysisType"] == "earnings_kpi"
    assert payload["comparisonPeriod"] == "prior_period"
    briefing = client.get(f"/runs/{payload['id']}/briefing").json()
    assert briefing["analysisType"] == "earnings_kpi"


def test_pdf_forbids_internal_strings_and_has_page_flow():
    briefing = {
        "runId": "run-pdf",
        "title": "Earnings & KPI Review · AAPL",
        "generatedAt": "2026-08-25T12:00:00Z",
        "executiveSummary": "Verified revenue and income facts for Apple.",
        "analysisTitle": "Earnings & KPI Review",
        "analysisKind": "live",
        "kpiRows": [
            {
                "metric": "Revenue",
                "currentValue": 100,
                "priorValue": 80,
                "delta": 20,
                "pctChange": 25.0,
                "unit": "USD",
                "currentPeriod": "2025-09-27",
            }
        ],
        "claims": [
            {
                "id": "c1",
                "text": "Revenue increased versus the prior annual period.",
                "company": "AAPL",
                "severity": "medium",
                "priorityRationale": "Includes a verified financial fact",
                "whyItMatters": "Period-over-period movement can change earnings interpretation.",
                "citations": [
                    {
                        "label": "Item 8",
                        "source": "0000320193-25-000079",
                        "url": "https://www.sec.gov/Archives/edgar/data/320193/000032019325000079/aapl-20250927.htm",
                        "excerpt": "Item 8. Financial Statements and Supplementary Data.",
                        "section": "Item 8",
                    }
                ],
            }
        ],
    }
    run = {
        "id": "run-pdf",
        "companies": ["AAPL"],
        "dataSource": "live",
        "sample": False,
        "comparisonPeriod": "prior_period",
        "sourcesRetrievedAt": "2026-08-25T12:00:00Z",
        "liveFilings": [
            {
                "form": "10-K",
                "filingDate": "2025-10-31",
                "accession": "0000320193-25-000079",
                "url": "https://www.sec.gov/Archives/edgar/data/320193/000032019325000079/aapl-20250927.htm",
            }
        ],
    }
    pdf = build_report_pdf(briefing, run)
    assert pdf.startswith(b"%PDF")
    # Cover + overview + densified content pages (sparse one-card pages are merged).
    assert pdf_page_count(pdf) >= 4
    assert pdf_contains_forbidden(pdf) == []
    try:
        from pypdf import PdfReader
        from io import BytesIO

        text = "\n".join(p.extract_text() or "" for p in PdfReader(BytesIO(pdf)).pages)
    except Exception:
        text = pdf.decode("latin-1", errors="ignore")
    assert "Open filing" in text or "SOURCE APPENDIX" in text
    assert "Verification legend" in text or "source-supported inference" in text.lower()
    assert "edgar_html" not in text
    assert "section_fallback" not in text
    assert "evidence:" not in text.lower() or "evidence-linked" in text.lower()
    assert "364357000000" not in text
    raw = pdf.decode("latin-1", errors="ignore")
    assert "https://www.sec.gov/Archives" in raw or "Open filing" in text
    assert "364357000000" not in raw
    huge = dict(briefing)
    huge["kpiRows"] = [
        {
            "metric": "Revenue",
            "currentValue": 364357000000.0,
            "priorValue": 101500000000.0,
            "unit": "USD",
            "currentPeriod": "2025-09-27",
            "comparable": True,
        }
    ]
    formatted = build_report_pdf(huge, run)
    try:
        from pypdf import PdfReader
        from io import BytesIO

        formatted_text = "\n".join(p.extract_text() or "" for p in PdfReader(BytesIO(formatted)).pages)
    except Exception:
        formatted_text = formatted.decode("latin-1", errors="ignore")
    assert "$364.4B" in formatted_text or "364.4" in formatted_text
    assert "364357000000.0" not in formatted_text


def test_aaci_security_type_and_cik_padding():
    assert classify_security_type("Armada Acquisition Corp. III Warrant", "AACIW") == "warrant"
    assert classify_security_type("Apple Inc.", "AAPL") == "common"
    assert pad_cik(2092897) == "0002092897"
    assert pad_cik("320193") == "0000320193"


def test_earnings_must_not_claim_no_material_risk_changes():
    """Regression: earnings reports must not state Item 1A risk factors are unchanged."""
    from app.schemas.report_document import FindingBlock, ReportDocument, ReportMeta
    from app.services.report_assembly import build_deterministic_report, validate_report_against_pack

    pack = {
        "company": {"name": "Apple Inc.", "ticker": "AAPL", "cik": "0000320193"},
        "analysis_task": "earnings_kpi",
        "comparison_mode": "prior_comparable",
        "kpi_calculations": [
            {
                "metric": "Revenue",
                "current_display": "$94.9B",
                "prior_display": "$85.8B",
                "current_period_label": "Q3 FY2026",
                "prior_period_label": "Q3 FY2025",
                "comparable": True,
                "unit": "USD",
            }
        ],
        "risk_deltas": [],
        "material_events": [],
        "coverage": {},
        "verified_claim_seeds": [],
        "sources": [],
        "allowed_source_ids": [],
    }
    doc = build_deterministic_report(pack)
    blob = json.dumps(doc.model_dump()).lower()
    assert "no material risk" not in blob
    assert "risk factors were unchanged" not in blob
    assert "item 1a" not in blob
    for f in doc.findings:
        assert f.category != "risk_factor", f"Earnings finding wrongly categorized as risk_factor: {f.title}"

    poisoned = ReportDocument(
        meta=ReportMeta(
            company_name="Apple Inc.",
            ticker="AAPL",
            cik="0000320193",
            analysis_type="earnings_kpi",
            analysis_title="Earnings & KPI Review",
            comparison_mode="prior_comparable",
            generated_at="2026-08-25T12:00:00Z",
        ),
        executive_summary=(
            "Revenue rose versus the prior comparable quarter. "
            "No material risk changes were disclosed and Item 1A risk factors were unchanged. "
            "Critical accounting estimates were materially unchanged."
        ),
        findings=[
            FindingBlock(
                title="Risk factors unchanged",
                body="The Company disclosed no material changes to its risk factors.",
                fact_or_inference="fact",
                status="verified",
            ),
            FindingBlock(
                title="Accounting estimates stable",
                body="Critical accounting estimates were materially unchanged.",
                fact_or_inference="fact",
                status="verified",
            ),
        ],
        analyst_actions=["Confirm revenue bridge"],
        sources=[],
    )
    cleaned, _ = validate_report_against_pack(poisoned, pack, strict=False)
    blob2 = (cleaned.executive_summary + " " + " ".join(f.body for f in cleaned.findings)).lower()
    assert "item 1a" not in blob2
    assert "no material risk" not in blob2
    assert "risk factors" not in blob2 or "critical accounting" in blob2
    assert any("critical accounting" in f.body.lower() for f in cleaned.findings)
    assert not any("risk factors" in (f.body or "").lower() for f in cleaned.findings)


def test_inference_never_labeled_verified():
    """Regression: inference + verified is a contradictory label."""
    from app.schemas.report_document import FindingBlock, ReportDocument, ReportMeta
    from app.services.report_assembly import build_deterministic_report, validate_report_against_pack

    pack = {
        "company": {"name": "Apple Inc.", "ticker": "AAPL", "cik": "0000320193"},
        "analysis_task": "earnings_kpi",
        "comparison_mode": "prior_comparable",
        "kpi_calculations": [],
        "risk_deltas": [],
        "material_events": [],
        "coverage": {},
        "verified_claim_seeds": [
            {
                "text": "Durable demand drives pricing power across segments.",
                "severity": "medium",
                "whyItMatters": "Strategic positioning interpretation.",
                "whyItMattersKind": "inference",
                "badges": [{"state": "source_supported", "count": 1}],
                "citations": [],
            }
        ],
        "sources": [],
        "allowed_source_ids": [],
    }
    doc = build_deterministic_report(pack)
    for f in doc.findings:
        if f.fact_or_inference == "inference":
            assert f.status != "verified", f"Inference must not be 'verified': {f.title}"

    mislabeled = ReportDocument(
        meta=ReportMeta(
            company_name="Apple Inc.",
            ticker="AAPL",
            cik="0000320193",
            analysis_type="earnings_kpi",
            analysis_title="Earnings & KPI Review",
            comparison_mode="prior_comparable",
            generated_at="2026-08-25T12:00:00Z",
        ),
        executive_summary="Revenue increased versus the prior comparable period.",
        findings=[
            FindingBlock(
                title="Durable demand drives pricing power",
                body="The strong revenue suggests durable demand and pricing power in the market.",
                why_it_matters="This interpretation implies strategic positioning.",
                fact_or_inference="fact",
                status="verified",
                confidence="high",
            )
        ],
        sources=[],
    )
    fixed, _ = validate_report_against_pack(mislabeled, pack, strict=False)
    assert fixed.findings[0].fact_or_inference == "inference"
    assert fixed.findings[0].status != "verified"
    from app.services.report_assembly import report_to_briefing

    briefing = report_to_briefing(fixed, run_id="run-inf")
    assert briefing["claims"][0]["whyItMattersKind"] == "inference"
    assert "source-supported inference" in briefing["claims"][0]["priorityRationale"].lower()
    assert "inference · verified" not in briefing["claims"][0]["priorityRationale"].lower()


def test_item_1a_retrieval_completeness():
    """Regression: risk delta excerpts must include substantive themes, not one sentence."""
    from app.services.diff import readable_change_excerpt
    from app.services.risk_themes import (
        detect_incorporation_boilerplate,
        enrich_risk_delta,
        thematic_excerpt,
        theme_coverage_note,
        theme_hits,
    )

    old_text = (
        "Item 1A. Risk Factors. The Company depends on a limited number of suppliers. "
        "Components are subject to industry-wide shortages and price fluctuations."
    )
    new_text = (
        "Item 1A. Risk Factors. Except as set forth below, there have been no material changes "
        "to the Company's risk factors since the 2025 Form 10-K. "
        "The Company depends on a limited number of suppliers. "
        "Components are subject to industry-wide shortages, increasing costs, and significant "
        "price fluctuations. The Company's products and services depend on high-performance computing "
        "resources, including AI/ML workloads, and require substantial third-party cloud capacity. "
        "Lead times for critical components have extended and are expected to intensify. "
        "Business impact from these constraints may be material in future periods. "
        + ("Additional risk discussion. " * 80)
    )
    assert not detect_incorporation_boilerplate(new_text), "Long Item 1A with updates is not boilerplate"
    assert detect_incorporation_boilerplate(
        "Item 1A. Risk Factors are incorporated by reference from the prior Form 10-Q."
    )
    excerpt = readable_change_excerpt(
        change_type="modified", old_text=old_text, new_text=new_text
    )
    themed = thematic_excerpt(new_text)
    assert "component" in themed.lower() or "supplier" in themed.lower()
    assert "ai/ml" in themed.lower() or "computing" in themed.lower()
    assert "cloud" in themed.lower()
    assert "lead time" in themed.lower() or "lead times" in themed.lower()
    assert "intensify" in themed.lower() or "intensifying" in themed.lower()
    assert "@@" not in excerpt
    assert "+++" not in excerpt
    hits = theme_hits(new_text)
    assert "component_constraints_costs" in hits
    assert "ai_ml_computing" in hits
    assert "cloud_capacity" in hits
    assert "lead_times" in hits
    enriched = enrich_risk_delta({"excerpt": themed, "changeType": "modified", "heading": "Item 1A"})
    assert len(enriched["themes"]) >= 4
    note = theme_coverage_note("Item 1A. Risk factors were updated.")
    assert note is not None
    assert "partial" in note.lower()
    assert "complete risk-factor comparison" in note.lower()


def test_comparable_filing_url_resolved():
    """Regression: known AAPL accession must resolve to correct URL and KPI comparable role."""
    from app.services.report_assembly import _KNOWN_ACCESSIONS, build_source_appendix

    info = _KNOWN_ACCESSIONS.get("0000320193-25-000073")
    assert info is not None, "Known accession 0000320193-25-000073 must be registered"
    assert info["cik"] == "0000320193"
    assert "aapl-20250628.htm" in info["url"]
    assert "Archives/edgar/data/320193" in info["url"]

    sources = build_source_appendix(
        filings=[
            {
                "form": "10-Q",
                "filingDate": "2026-08-01",
                "accession": "0000320193-26-000020",
                "url": "https://www.sec.gov/Archives/edgar/data/320193/000032019326000020/aapl-20260627.htm",
                "priorAccession": "0000320193-26-000008",
                "priorFilingDate": "2026-05-02",
                "priorUrl": "https://www.sec.gov/Archives/edgar/data/320193/000032019326000008/aapl-20260329.htm",
                "cik": "0000320193",
            }
        ],
        evidence_map={},
        kpi_rows=[
            {
                "metric": "Revenue",
                "currentAccession": "0000320193-26-000020",
                "priorAccession": "0000320193-25-000073",
                "currentForm": "10-Q",
                "priorForm": "10-Q",
            }
        ],
        analysis_type="earnings_kpi",
    )
    by_acc = {s.accession: s for s in sources if s.accession}
    prior = by_acc["0000320193-25-000073"]
    assert prior.url == info["url"]
    assert prior.role == "comparable"
    assert "prior comparable" in prior.label.lower()
    q2 = by_acc.get("0000320193-26-000008")
    assert q2 is not None
    assert q2.role == "contextual"
    assert "filing-" not in prior.source_id
    assert "kpi-prior-" not in prior.source_id

def test_pdf_has_no_internal_ids():
    """Regression: PDF must not contain filing-*, kpi-prior-*, allowed_source_ids, or snake_case roles."""
    briefing = {
        "runId": "run-internal-ids",
        "title": "Earnings & KPI Review · AAPL",
        "generatedAt": "2026-08-25T12:00:00Z",
        "executiveSummary": "Verified revenue facts for Apple.",
        "analysisTitle": "Earnings & KPI Review",
        "analysisKind": "live",
        "kpiRows": [
            {
                "metric": "Revenue",
                "currentValue": 94930000000,
                "priorValue": 85777000000,
                "unit": "USD",
                "currentPeriod": "2026-06-28",
                "comparable": True,
            }
        ],
        "claims": [
            {
                "id": "c1",
                "text": "Revenue increased versus the prior comparable period.",
                "company": "AAPL",
                "severity": "medium",
                "priorityRationale": "Verified fact",
                "whyItMatters": "Period-over-period movement changes interpretation.",
                "whyItMattersKind": "inference",
                "citations": [
                    {
                        "label": "Item 8",
                        "source": "0000320193-25-000073",
                        "url": "https://www.sec.gov/Archives/edgar/data/320193/000032019325000073/aapl-20250628.htm",
                        "excerpt": "Item 8. Financial Statements.",
                        "section": "Item 8",
                    }
                ],
            }
        ],
    }
    run = {
        "id": "run-internal-ids",
        "companies": ["AAPL"],
        "dataSource": "live",
        "sample": False,
        "comparisonPeriod": "prior_comparable",
        "liveFilings": [
            {
                "form": "10-Q",
                "filingDate": "2025-08-01",
                "accession": "0000320193-25-000073",
                "url": "https://www.sec.gov/Archives/edgar/data/320193/000032019325000073/aapl-20250628.htm",
            }
        ],
    }
    pdf = build_report_pdf(briefing, run)
    try:
        from pypdf import PdfReader
        from io import BytesIO

        text = "\n".join(p.extract_text() or "" for p in PdfReader(BytesIO(pdf)).pages)
    except Exception:
        text = pdf.decode("latin-1", errors="ignore")
    text_lower = text.lower()
    assert "filing-" not in text_lower or "filing-date" in text_lower, "Internal filing-* IDs in PDF"
    assert "kpi-prior-" not in text_lower, "Internal kpi-prior-* IDs in PDF"
    assert "kpi-cur-" not in text_lower, "Internal kpi-cur-* IDs in PDF"
    assert "allowed_source_ids" not in text_lower, "Internal schema key in PDF"
    assert "return_schema" not in text_lower, "Internal schema key in PDF"
    assert "inference" not in text.split("verified")[0] if "verified" in text else True, "Inference · verified contradiction"
    forbidden = pdf_contains_forbidden(pdf)
    assert forbidden == [], f"Forbidden patterns in PDF: {forbidden}"
    # Audience roles should be friendly
    if "audience" in text_lower:
        assert "fp&a" not in text_lower, "Raw FP&A role visible to customer"
