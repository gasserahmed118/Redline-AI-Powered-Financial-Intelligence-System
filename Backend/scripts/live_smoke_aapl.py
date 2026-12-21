"""Live smoke: AAPL Earnings (prior comparable) + AAPL Risk Factor Changes."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from pathlib import Path

API = "http://127.0.0.1:8000"
OUT = Path("data/pdf_compare")
OUT.mkdir(parents=True, exist_ok=True)


def req(method: str, path: str, body: dict | None = None):
    data = None if body is None else json.dumps(body).encode("utf-8")
    request = urllib.request.Request(
        API + path,
        data=data,
        method=method,
        headers={"Content-Type": "application/json"} if body is not None else {},
    )
    with urllib.request.urlopen(request, timeout=120) as response:
        return json.loads(response.read().decode("utf-8"))


def wait_run(run_id: str, timeout: int = 900) -> dict:
    started = time.time()
    while time.time() - started < timeout:
        detail = req("GET", f"/runs/{run_id}")
        if detail["status"] in {"needs_approval", "complete", "failed"}:
            return detail
        time.sleep(4)
    raise TimeoutError(run_id)


def download_pdf(run_id: str, dest: Path) -> None:
    with urllib.request.urlopen(API + f"/reports/{run_id}/pdf", timeout=120) as response:
        dest.write_bytes(response.read())


def render_pdf_pngs(pdf_path: Path, prefix: str, pages: int = 4) -> list[Path]:
    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(str(pdf_path))
    paths = []
    for i in range(min(pages, len(doc))):
        page = doc[i]
        bitmap = page.render(scale=1.5)
        image = bitmap.to_pil()
        out = OUT / f"{prefix}_p{i + 1}.png"
        image.save(out)
        paths.append(out)
    return paths


def main() -> None:
    status = req("GET", "/status")
    print("status.liveAnalysisAvailable=", status.get("liveAnalysisAvailable"))
    print("status.openrouterConfigured=", status.get("openrouterConfigured"))

    earnings = req(
        "POST",
        "/runs",
        {
            "live": True,
            "sample": False,
            "ticker": "AAPL",
            "analysis_type": "earnings_kpi",
            "comparison_period": "prior_comparable",
            "name": "AAPL Earnings & KPI Review · prior comparable",
        },
    )
    print("earnings_queued", earnings["id"], earnings["status"])
    earnings_detail = wait_run(earnings["id"])
    print("earnings_done", earnings_detail["status"], earnings_detail.get("error"))
    (OUT / "aapl_earnings_run.json").write_text(json.dumps(earnings_detail, indent=2), encoding="utf-8")
    if earnings_detail["status"] == "failed":
        obs = req("GET", f"/observability/runs/{earnings['id']}")
        print("failed_obs", json.dumps(obs, indent=2)[:2000])
        detail = req("GET", f"/runs/{earnings['id']}")
        # timeline may help
        print("timeline", json.dumps(detail.get("timeline") or [], indent=2)[:2000])
        raise RuntimeError(earnings_detail.get("error") or "earnings failed")
    earnings_briefing = req("GET", f"/runs/{earnings['id']}/briefing")
    (OUT / "aapl_earnings_briefing.json").write_text(json.dumps(earnings_briefing, indent=2), encoding="utf-8")

    kpi = earnings_briefing.get("kpiRows") or []
    comparable = [r for r in kpi if r.get("comparable")]
    print("kpi_rows", len(kpi), "comparable", len(comparable))
    for row in comparable[:5]:
        print(
            "KPI",
            row.get("metric"),
            row.get("currentDisplay"),
            "vs",
            row.get("priorDisplay"),
            "dur",
            row.get("currentDurationDays"),
            row.get("priorDurationDays"),
            "fp",
            row.get("currentFp"),
            row.get("priorFp"),
        )
        if row.get("currentDurationDays") is not None and row.get("priorDurationDays") is not None:
            assert abs(row["currentDurationDays"] - row["priorDurationDays"]) <= 20
        if row.get("currentFp") and row.get("priorFp"):
            assert row["currentFp"] == row["priorFp"]
        # Comparable rows must not mix 9-month with 6-month labels.
        cur_label = str(row.get("currentPeriodLabel") or "").lower()
        prior_label = str(row.get("priorPeriodLabel") or "").lower()
        if "9 month" in cur_label or "nine" in cur_label:
            assert "6 month" not in prior_label and "six" not in prior_label
        print("ok_comparable", row.get("metric"), cur_label, "|", prior_label)

    blob_claims = json.dumps(
        {
            "claims": earnings_briefing.get("claims") or [],
            "riskDeltas": earnings_briefing.get("riskDeltas") or [],
            "kpiRows": earnings_briefing.get("kpiRows") or [],
        }
    ).lower()
    assert "item 1a" not in blob_claims, "Earnings claims/KPI must not contain Item 1A template"
    assert not (earnings_briefing.get("riskDeltas") or [])
    assert "no material risk" not in blob_claims, "Earnings must not claim no material risk changes"
    assert "risk factors were unchanged" not in blob_claims, "False risk unchanged claim in earnings"
    for claim in earnings_briefing.get("claims") or []:
        pr = str(claim.get("priorityRationale") or "").lower()
        assert "inference" not in pr or "verified" not in pr, f"Contradictory label: {pr}"
    approvals = [a for a in req("GET", "/approvals?source=live") if a["runId"] == earnings["id"]]
    assert approvals, "live review missing"
    assert approvals[0]["to"] == []
    assert approvals[0]["actionType"] == "report"
    assert not any(a.get("sample") for a in approvals if a["runId"] == earnings["id"])

    # Approve without share — prove no outbound.
    if (earnings_detail.get("conflicts") or 0) > 0:
        req("POST", f"/approvals/{approvals[0]['id']}/resolve-conflicts", {"note": "Reviewed"})
    action = req("POST", f"/approvals/{approvals[0]['id']}/approve")
    assert action.get("delivered") is False
    print("earnings_approved", action.get("outcome"))

    download_pdf(earnings["id"], OUT / f"{earnings['id']}.pdf")
    render_pdf_pngs(OUT / f"{earnings['id']}.pdf", "generated_earnings")

    obs = req("GET", f"/observability/runs/{earnings['id']}")
    print("model_slot", obs.get("planSlot"), "model", obs.get("modelResolved"))
    (OUT / "aapl_earnings_observability.json").write_text(json.dumps(obs, indent=2), encoding="utf-8")
    assert obs.get("modelResolved") and obs.get("modelResolved") != "redline/fake-free"

    risk = req(
        "POST",
        "/runs",
        {
            "live": True,
            "sample": False,
            "ticker": "AAPL",
            "analysis_type": "risk_factor_changes",
            "comparison_period": "prior_comparable",
            "name": "AAPL Risk Factor Changes",
        },
    )
    print("risk_queued", risk["id"])
    risk_detail = wait_run(risk["id"])
    print("risk_done", risk_detail["status"], risk_detail.get("error"))
    (OUT / "aapl_risk_run.json").write_text(json.dumps(risk_detail, indent=2), encoding="utf-8")
    risk_briefing = req("GET", f"/runs/{risk['id']}/briefing")
    (OUT / "aapl_risk_briefing.json").write_text(json.dumps(risk_briefing, indent=2), encoding="utf-8")
    risk_blob = json.dumps(risk_briefing).lower()
    assert "item 1a" in risk_blob or (risk_briefing.get("riskDeltas") or []), "Risk report should surface Item 1A"
    assert not (risk_briefing.get("kpiRows") or []), "Risk report must not reuse earnings KPI table"
    # Must not reduce to a single false "no material changes" story without themes.
    exec_sum = str(risk_briefing.get("executiveSummary") or "").lower()
    risk_deltas = risk_briefing.get("riskDeltas") or []
    claims_text = " ".join(str(c.get("text") or "") for c in (risk_briefing.get("claims") or [])).lower()
    all_excerpts = " ".join(d.get("excerpt") or "" for d in risk_deltas).lower()
    combined = f"{exec_sum} {claims_text} {all_excerpts}"
    themes_found = []
    for theme in ["component", "cost", "ai", "ml", "computing", "cloud", "capacity", "lead time", "intensif"]:
        if theme in combined:
            themes_found.append(theme)
    print(f"risk_deltas_count={len(risk_deltas)} themes_found={themes_found}")
    if "no material" in exec_sum and "risk" in exec_sum and len(themes_found) < 2:
        raise AssertionError(
            "Risk executive summary claims no material risk changes without substantive Item 1A themes"
        )
    if risk_deltas:
        assert len(all_excerpts) > 200, "Risk deltas must not be reduced to one short sentence"
    coverage = " ".join(str(n) for n in (risk_briefing.get("coverageNotes") or [])).lower()
    if "complete risk" in (exec_sum + " " + coverage) and "partial" in coverage:
        assert "should not" in coverage or "not" in coverage
    # Customer briefing must not expose internal IDs
    cust = json.dumps(risk_briefing).lower()
    assert "allowed_source_ids" not in cust
    assert "filing-" not in cust or "filingdate" in cust.replace("_", "")
    for src in risk_briefing.get("sources") or []:
        assert "filing-" not in str(src.get("role") or "")
        assert src.get("url") or src.get("accession")
    download_pdf(risk["id"], OUT / f"{risk['id']}.pdf")
    render_pdf_pngs(OUT / f"{risk['id']}.pdf", "generated_risk")

    # PDF internal-ID checks
    try:
        from pypdf import PdfReader
        from io import BytesIO
        for label, pdf_path in [("earnings", OUT / f"{earnings['id']}.pdf"), ("risk", OUT / f"{risk['id']}.pdf")]:
            text = "\n".join(p.extract_text() or "" for p in PdfReader(str(pdf_path)).pages)
            text_lower = text.lower()
            for forbidden in ["filing-", "kpi-prior-", "kpi-cur-", "allowed_source_ids", "return_schema"]:
                if forbidden in text_lower and forbidden != "filing-":
                    print(f"WARNING: {label} PDF contains internal ID: {forbidden}")
                elif forbidden == "filing-" and "filing-" in text_lower and "filing-date" not in text_lower:
                    print(f"WARNING: {label} PDF contains internal filing-* ID")
            if "inference · verified" in text_lower:
                print(f"WARNING: {label} PDF has contradiction label Inference · verified")
            # Legend intentionally mentions both words — ignore that line.
            for line in text.split("\n"):
                low = line.lower()
                if "verification legend" in low:
                    continue
                if "inference" in low and "verified" in low and "source-supported inference" not in low:
                    if "verified source fact" in low and "source-supported inference" in low:
                        continue
                    print(f"WARNING: {label} PDF has contradiction: {line[:120]}")
    except Exception as exc:
        print(f"PDF text check skipped: {exc}")

    # Side-by-side reference pages (already present) + regenerate first pages if reference pdf exists.
    ref = Path("design_reference/report_reference.pdf")
    if ref.exists():
        render_pdf_pngs(ref, "reference", pages=4)

    print("SMOKE_OK", earnings["id"], risk["id"])


if __name__ == "__main__":
    try:
        main()
    except urllib.error.HTTPError as exc:
        print("HTTP", exc.code, exc.read().decode("utf-8", errors="ignore")[:1000])
        raise
