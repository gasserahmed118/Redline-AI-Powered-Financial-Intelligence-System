"""FastAPI routers aligned to the Redline frontend contract."""

from __future__ import annotations

import asyncio
from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, EmailStr

from app.config import get_settings
from app.schemas.analysis_tasks import all_task_cards, normalize_analysis_type, task_card
from app.services import sec_catalog
from app.services.email_action import email_delivery_configured
from app.services.pdf_report import build_report_pdf
from app.services.recipients import recommend_recipients
from app.services.source_ref import assert_run_cik_matches_sources, classify_security_type, pad_cik
from app.services.tickers import resolve as offline_resolve
from app.db_store import store
from app.workflow.orchestrator import orchestrator

router = APIRouter()


class CompanyIn(BaseModel):
    ticker: str
    cik: str | None = None
    name: str | None = None


class ContactIn(BaseModel):
    name: str
    email: EmailStr
    organization: str = ""
    role: str = ""
    department: str = ""


class RejectIn(BaseModel):
    reason: str = ""


class ShareIn(BaseModel):
    contact_ids: list[str] = []


class ResolveConflictsIn(BaseModel):
    note: str = ""


class EditApprovalIn(BaseModel):
    renderedActionBytes: str | None = None
    body: str | None = None


class RunCreateIn(BaseModel):
    brief_text: str | None = None
    name: str | None = None
    live: bool = False
    sample: bool = False
    ticker: str | None = None
    analysis_type: str | None = None
    comparison_period: str | None = None
    idempotency_key: str | None = None


def _run_summary(run: dict) -> dict:
    sample = bool(run.get("sample") or run.get("dataSource") == "sample")
    data_source = run.get("dataSource") or ("sample" if sample else "live")
    return {
        "id": run["id"],
        "name": run["name"],
        "status": run["status"],
        "startedAt": run["startedAt"],
        "completedAt": run.get("completedAt"),
        "companies": run.get("companies", []),
        "ciks": run.get("ciks", []),
        "filings": run.get("filings", 0),
        "federalRegisterItems": run.get("federalRegisterItems", 0),
        "conflicts": run.get("conflicts", 0),
        "sample": sample,
        "dataSource": data_source,
        "analysisType": run.get("analysisType"),
        "analysisTitle": run.get("analysisTitle"),
        "comparisonPeriod": run.get("comparisonPeriod"),
        "sourcesRetrievedAt": run.get("sourcesRetrievedAt"),
        "failedStage": run.get("failedStage"),
        "error": run.get("error"),
        "insufficientEvidence": bool(run.get("insufficientEvidence")),
    }


async def _approval_view(approval: dict) -> dict:
    payload = approval.get("payload") or {}
    run = await store.get_run(approval.get("runId", "")) or {}
    sample = bool(run.get("sample") or run.get("dataSource") == "sample")
    return {
        "id": approval["id"],
        "runId": approval["runId"],
        "title": approval["title"],
        "renderedActionBytes": approval["renderedActionBytes"],
        "createdAt": approval["createdAt"],
        "risk": approval.get("risk", "medium"),
        "actionType": approval.get("action_type") or "report",
        "to": payload.get("to") or [],
        "subject": payload.get("subject") or "",
        "body": payload.get("body") or payload.get("report_markdown") or "",
        "reason": approval.get("reason") or approval.get("recommendation")
        or "Review the evidence, then approve, request changes, or reject.",
        "runName": run.get("name"),
        "runCompanies": run.get("companies", []),
        "runConflicts": run.get("conflicts", 0),
        "sample": sample,
        "dataSource": run.get("dataSource") or ("sample" if sample else "live"),
        "analysisType": run.get("analysisType"),
        "analysisTitle": run.get("analysisTitle"),
        "status": approval.get("status"),
        "conflictsResolved": bool(approval.get("conflictsResolved")),
        "recipientRecommendations": approval.get("recipientRecommendations")
        or recommend_recipients(
            analysis_type=run.get("analysisType"),
            contacts=await store.list_contacts(),
            companies=run.get("companies") or [],
        ),
        "emailDelivery": approval.get("emailDelivery")
        or ("connected" if email_delivery_configured() else "not_connected"),
        "emailDeliveryMessage": (
            None
            if email_delivery_configured()
            else "Email delivery is not connected"
        ),
    }


def _action_view(action: dict) -> dict:
    return {
        "id": action["id"],
        "action": action.get("action") or action.get("actionType") or "action",
        "actionType": action.get("actionType") or action.get("action") or "action",
        "status": action["status"],
        "actor": action.get("actor") or "operator",
        "timestamp": action["timestamp"],
        "bytesHash": action.get("bytesHash", ""),
        "runId": action.get("runId"),
        "runName": action.get("runName"),
        "companies": action.get("companies", []),
        "subject": action.get("subject"),
        "recipient": action.get("recipient"),
        "recipients": action.get("recipients") or (
            [action.get("recipient")] if action.get("recipient") else []
        ),
        "outcome": action.get("outcome"),
        "delivered": bool(action.get("delivered")),
        "reason": action.get("reason"),
    }


@router.get("/health")
async def health() -> dict:
    return {"status": "ok", "service": "redline"}


@router.get("/dashboard")
async def dashboard() -> dict:
    return await store.dashboard()


@router.get("/watchlist")
async def watchlist() -> list:
    return await store.list_companies()


@router.post("/watchlist")
async def add_company(payload: CompanyIn) -> dict:
    ticker = payload.ticker.strip().upper()
    cik = (payload.cik or "").strip()
    name = (payload.name or "").strip()
    if not cik or not name:
        # Prefer official cached SEC catalog; fall back to offline map.
        try:
            rows = await sec_catalog.refresh_catalog()
            resolved = sec_catalog.resolve(ticker=ticker, name=name or None)
            if resolved is None:
                # Ensure catalog is searched even if refresh returned offline
                page = sec_catalog.search(ticker, page=1, page_size=1, rows=rows)
                resolved = page["items"][0] if page["items"] else offline_resolve(ticker=ticker, name=name or None)
        except Exception:
            resolved = offline_resolve(ticker=ticker, name=name or None)
        if resolved:
            cik = cik or resolved["cik"]
            name = name or resolved["name"]
    if not cik:
        raise HTTPException(400, "Unable to resolve that company")
    if not name:
        name = ticker
    return await store.add_company(ticker, cik, name)


@router.delete("/watchlist/{company_id}")
async def remove_company(company_id: str) -> dict:
    if not await store.remove_company(company_id):
        raise HTTPException(404, "company not found")
    return {"ok": True}


@router.get("/companies/search")
async def companies_search(
    q: str = "",
    limit: int = 8,
    page: int = 1,
    page_size: int | None = None,
    exchange: str = "",
) -> dict | list:
    """Official SEC catalog search with pagination. Legacy callers may omit page."""
    await sec_catalog.refresh_catalog()
    size = page_size if page_size is not None else limit
    size = max(1, min(int(size or 25), 100))
    result = sec_catalog.search(q, exchange=exchange or None, page=page, page_size=size)
    # Backward-compatible list response when only q/limit provided without page_size
    if page_size is None and page == 1 and not exchange:
        return result["items"][: max(1, min(int(limit or 8), 25))]
    return result


@router.get("/companies/catalog")
async def companies_catalog(
    page: int = 1,
    page_size: int = 25,
    exchange: str = "",
    q: str = "",
    analyzable: bool = False,
) -> dict:
    await sec_catalog.refresh_catalog()
    result = sec_catalog.search(
        q,
        exchange=exchange or None,
        page=page,
        page_size=page_size,
        analyzable_only=analyzable,
    )
    result["exchanges"] = sec_catalog.exchanges()
    return result


@router.get("/runs")
async def list_runs() -> list:
    return [_run_summary(r) for r in await store.list_runs()]


@router.post("/runs")
async def start_run(payload: RunCreateIn | None = None) -> dict:
    brief = None
    live = False
    sample = False
    companies = None
    analysis_type = None
    comparison_period = None
    if payload:
        brief = payload.brief_text or payload.name
        live = bool(payload.live)
        sample = bool(payload.sample) or (not live and "demo" in (brief or "").lower())
        analysis_type = normalize_analysis_type(payload.analysis_type)
        comparison_period = payload.comparison_period
        if payload.ticker:
            await sec_catalog.refresh_catalog()
            resolved = sec_catalog.resolve(ticker=payload.ticker)
            if not resolved:
                raise HTTPException(400, "Company not found in SEC catalog")
            resolved = dict(resolved)
            resolved["cik"] = pad_cik(resolved["cik"])
            security_type = classify_security_type(resolved.get("name"), resolved.get("ticker"))
            resolved["securityType"] = security_type
            task = task_card(analysis_type)
            unsupported = set(task.get("unsupported_security_types") or [])
            if security_type == "etf" and live:
                raise HTTPException(
                    400,
                    f"{task['title']} is not available for ETFs. Choose a public-company registrant.",
                )
            if security_type in unsupported and live and security_type != "etf":
                # Warrant/unit/right tickers are aliases for the same registrant CIK.
                resolved["securityWarning"] = (
                    f"{resolved.get('ticker')} is a {security_type} ticker. "
                    "Redline will analyze the registrant using its CIK."
                )
            companies = [resolved]
            await store.add_company(resolved["ticker"], resolved["cik"], resolved["name"])
            if not brief:
                brief = f"{task['title']} · {resolved['ticker']}"
    if live and sample:
        sample = False
    run = await orchestrator.start_run(
        brief,
        live=live,
        sample=sample or not live,
        companies=companies,
        background=live,
        analysis_type=analysis_type,
        comparison_period=comparison_period,
        idempotency_key=payload.idempotency_key if payload else None,
    )
    summary = _run_summary(run)
    summary["cost_usd"] = 0
    return summary


@router.get("/analysis-tasks")
async def analysis_tasks() -> dict:
    return {"items": all_task_cards()}


@router.get("/runs/{run_id}")
async def get_run(run_id: str) -> dict:
    run = await store.get_run(run_id)
    if not run:
        raise HTTPException(404, "run not found")
    detail = _run_summary(run)
    detail["timeline"] = run.get("timeline", [])
    detail["liveFilings"] = run.get("liveFilings") or []
    detail["coverage"] = run.get("coverage") or {}
    detail["kpiRows"] = run.get("kpiRows") or []
    detail["riskDeltas"] = run.get("riskDeltas") or []
    detail["materialEvents"] = run.get("materialEvents") or []
    return detail


@router.get("/runs/{run_id}/briefing")
async def get_briefing(run_id: str) -> dict:
    briefing = await store.get_briefing(run_id)
    if not briefing:
        raise HTTPException(404, "briefing not found")
    run = await store.get_run(run_id) or {}
    briefing = dict(briefing)
    briefing.setdefault("analysisKind", "live" if run.get("dataSource") == "live" else "sample")
    briefing.setdefault("sourcesRetrievedAt", run.get("sourcesRetrievedAt"))
    briefing.setdefault("analysisType", run.get("analysisType"))
    briefing.setdefault("analysisTitle", run.get("analysisTitle"))
    briefing.setdefault("comparisonPeriod", run.get("comparisonPeriod"))
    briefing.setdefault("kpiRows", run.get("kpiRows") or [])
    briefing.setdefault("riskDeltas", run.get("riskDeltas") or [])
    briefing.setdefault("materialEvents", run.get("materialEvents") or [])
    briefing.setdefault("coverage", run.get("coverage") or {})
    return briefing


@router.get("/reports/{run_id}/pdf")
async def download_report_pdf(run_id: str) -> Response:
    briefing = await store.get_briefing(run_id)
    run = await store.get_run(run_id)
    if not briefing or not run:
        raise HTTPException(404, "report not found")
    if run.get("dataSource") == "live":
        run_ciks = {pad_cik(c) for c in (run.get("ciks") or [])}
        refs = []
        for claim in briefing.get("claims") or []:
            for cit in claim.get("citations") or []:
                if cit.get("cik"):
                    refs.append({"cik": cit.get("cik"), "accession": cit.get("accession")})
        for filing in run.get("liveFilings") or []:
            if filing.get("cik"):
                refs.append({"cik": filing.get("cik"), "accession": filing.get("accession")})
        try:
            assert_run_cik_matches_sources(run_ciks, refs)
        except Exception as exc:
            raise HTTPException(409, str(exc)) from exc
    pdf = build_report_pdf(briefing, run)
    companies = "-".join(run.get("companies") or ["report"])[:40]
    filename = f"redline-{companies}-{run_id}.pdf"
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/runs/{run_id}/cancel")
async def cancel_run(run_id: str) -> dict:
    if not orchestrator.cancel(run_id):
        raise HTTPException(404, "run not found")
    return {"cancelled": True}


@router.get("/approvals")
async def list_approvals(source: str = "all") -> list:
    approvals = await store.list_approvals(pending_only=True)
    rows = await asyncio.gather(*[_approval_view(a) for a in approvals])
    if source == "live":
        return [r for r in rows if not r.get("sample")]
    if source == "sample":
        return [r for r in rows if r.get("sample")]
    return rows


@router.post("/approvals/{approval_id}/approve")
async def approve(approval_id: str) -> dict:
    try:
        return _action_view(await orchestrator.approve(approval_id))
    except KeyError:
        raise HTTPException(404, "approval not found") from None
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None


@router.post("/approvals/{approval_id}/reject")
async def reject(approval_id: str, payload: RejectIn) -> dict:
    try:
        return _action_view(await orchestrator.reject(approval_id, payload.reason))
    except KeyError:
        raise HTTPException(404, "approval not found") from None


@router.post("/approvals/{approval_id}/resolve-conflicts")
async def resolve_conflicts(approval_id: str, payload: ResolveConflictsIn) -> dict:
    try:
        updated = await orchestrator.resolve_conflicts(approval_id, payload.note)
        return await _approval_view(updated)
    except KeyError:
        raise HTTPException(404, "approval not found") from None


@router.post("/approvals/{approval_id}/request-changes")
async def request_changes(approval_id: str, payload: RejectIn) -> dict:
    try:
        return _action_view(await orchestrator.request_changes(approval_id, payload.reason))
    except KeyError:
        raise HTTPException(404, "approval not found") from None


@router.post("/approvals/{approval_id}/share")
async def share_report(approval_id: str, payload: ShareIn) -> dict:
    try:
        return _action_view(await orchestrator.share(approval_id, contact_ids=payload.contact_ids))
    except KeyError:
        raise HTTPException(404, "approval not found") from None
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None


@router.patch("/approvals/{approval_id}")
async def edit_approval(approval_id: str, payload: EditApprovalIn) -> dict:
    existing = await store.get_approval(approval_id)
    if not existing:
        raise HTTPException(404, "approval not found")
    fields: dict = {}
    if payload.body is not None:
        current_payload = dict(existing.get("payload") or {})
        current_payload["body"] = payload.body
        fields["payload"] = current_payload
    if payload.renderedActionBytes is not None:
        fields["renderedActionBytes"] = payload.renderedActionBytes
    elif payload.body is not None:
        cp = fields["payload"]
        subject = cp.get("subject") or existing.get("title") or "Redline report"
        fields["renderedActionBytes"] = f"Subject: {subject}\n\n{payload.body}"
    if not fields:
        raise HTTPException(400, "nothing to update")
    updated = await store.update_approval(approval_id, **fields)
    if not updated:
        raise HTTPException(404, "approval not found")
    return await _approval_view(updated)


@router.get("/actions")
async def list_actions() -> list:
    return [_action_view(a) for a in await store.list_actions()]


@router.get("/contacts")
async def list_contacts() -> list:
    return await store.list_contacts()


@router.post("/contacts")
async def add_contact(payload: ContactIn) -> dict:
    return await store.add_contact(
        payload.name,
        str(payload.email),
        payload.organization,
        role=payload.role,
        department=payload.department,
    )


@router.delete("/contacts/{contact_id}")
async def remove_contact(contact_id: str) -> dict:
    if not await store.remove_contact(contact_id):
        raise HTTPException(404, "contact not found")
    return {"ok": True}


@router.get("/status")
async def system_status() -> dict:
    settings = get_settings()
    dash = await store.dashboard()
    runs = await store.list_runs()
    live_ready = bool(settings.sec_user_agent) and bool(settings.openrouter_api_key)
    return {
        "ok": True,
        "service": "redline",
        "runs": len(runs),
        "lastRunId": dash.get("lastRunId"),
        "lastRunStatus": dash.get("lastRunStatus"),
        "sourcesProcessed": dash.get("sourcesProcessed", 0),
        "verifiedClaims": dash.get("verifiedClaims", 0),
        "pendingApprovals": dash.get("pendingApprovals", 0),
        # Customer-safe readiness flags only (no keys, model IDs, or costs)
        "liveAnalysisAvailable": live_ready,
        "liveAnalysisMessage": (
            None
            if live_ready
            else "Live analysis needs a configured connection to official filings. Sample Demo remains available."
        ),
        # Operator-oriented fields retained for existing tests/scripts
        "modelMode": settings.model_mode,
        "dataMode": settings.data_mode,
        "costUsdTotal": 0,
        "openrouterConfigured": bool(settings.openrouter_api_key),
        "hfConfigured": bool(settings.hf_token),
        "emailDeliveryConnected": email_delivery_configured(),
    }


@router.get("/observability/runs/{run_id}")
async def observability_run(run_id: str) -> dict:
    """Operator diagnostics only — model IDs never appear on customer run/briefing payloads."""
    run = await store.get_run(run_id)
    if not run:
        raise HTTPException(404, "run not found")
    resolved = run.get("model_resolved")
    trace = run.get("routerTrace") or []
    slot = None
    for attempt in reversed(trace):
        if attempt.get("ok"):
            slot = attempt.get("slot")
            break
    return {
        "runId": run_id,
        "mode": run.get("mode"),
        "dataSource": run.get("dataSource"),
        "modelResolved": resolved,
        "planSlot": slot,
        "routerTrace": trace,
        "failedStage": run.get("failedStage"),
    }


@router.get("/observability/summary")
async def observability_summary() -> dict:
    status = await system_status()
    runs = await store.list_runs()
    return {
        "runs": status["runs"],
        "cost_usd_total": 0,
        "modes": sorted({r.get("mode") for r in runs if r.get("mode")}),
        "modelMode": status.get("modelMode"),
        "dataMode": status.get("dataMode"),
        "lastRunId": status["lastRunId"],
    }
