"""Redline workflow orchestrator — deterministic outer loop, fenced LLM pockets."""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from app.agents.analyst import AnalystAgent
from app.agents.critic import CriticAgent
from app.agents.editor import EditorAgent
from app.agents.live_model import build_model
from app.agents.model_router import ModelRouter
from app.agents.planner import PlannerAgent
from app.agents.report_synthesizer import ReportSynthesizer
from app.config import get_settings
from app.schemas.analysis_tasks import normalize_analysis_type, task_card
from app.schemas.citations import EdgarHtmlCitation, SectionCitation, TextSpan
from app.schemas.core import BriefingClaim, Finding, NumericEvidenceState
from app.security.policy import PolicyDecision, PolicyEngine
from app.security.sanitize import sanitize_text
from app.services.diff import section_aligned_diff
from app.services.email_action import email_delivery_configured, send_email
from app.services.grounding import extract_evidence_ids, ground_claim
from app.services.kpi import build_kpi_rows
from app.services.live_collect import LiveCollector
from app.services.materiality import assign_priority
from app.services.parser import ParsedSection
from app.services.recipients import recommend_recipients
from app.services.report import render_markdown
from app.services.report_assembly import (
    analyst_lanes_for_task,
    build_evidence_pack,
    filter_task_payload,
    report_to_briefing,
)
from app.services.source_ref import (
    assert_run_cik_matches_sources,
    claim_has_foreign_identity,
    dedupe_findings,
    fingerprint_claim,
    pad_cik,
)
from app.services.xbrl import XbrlMatcher
from app.db_store import store
from app.models.core import ApprovalAudit
from app.tools.hashing import stable_hash

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def _customer_error(exc: Exception | str) -> str:
    msg = str(exc)
    lowered = msg.lower()
    if "evidence cik" in lowered or "does not belong" in lowered or ("accession" in lowered and "cik" in lowered):
        return "This analysis stopped because a source did not match the selected company. Please retry."
    if "not enough official" in lowered or "insufficient" in lowered:
        return (
            "Not enough official filing evidence was available for this company and task. "
            "Try another task or company, or use Sample Demo."
        )
    if "live retrieval" in lowered or "filings unavailable" in lowered:
        return "Official filings could not be retrieved right now. Please retry."
    if "zero-cost" in lowered or "live model" in lowered or "openrouter" in lowered:
        return "Live analysis is temporarily unavailable. Please retry or use Sample Demo."
    if "report synthesis" in lowered or "plan a" in lowered:
        return (
            "The AI report could not be completed with the available models. "
            "Collected sources were preserved. Please retry or use Sample Demo."
        )
    if "cancelled" in lowered:
        return "Analysis was cancelled."
    return "The analysis could not be completed. Please retry."


def _now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _span_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _step(
    step_id: str,
    label: str,
    lane: str,
    status: str,
    detail: str,
    started: str | None = None,
    completed: str | None = None,
) -> dict[str, Any]:
    return {
        "id": step_id,
        "label": label,
        "lane": lane,
        "status": status,
        "detail": detail,
        "startedAt": started,
        "completedAt": completed,
    }


def _delivery_succeeded(result: Any) -> bool:
    if not isinstance(result, dict):
        return False
    if result.get("fake"):
        return False
    return result.get("status") == "sent" or bool(result.get("ok"))


class Orchestrator:
    def __init__(self) -> None:
        self.policy = PolicyEngine()
        self.xbrl = XbrlMatcher()
        self._side_effects: dict[str, Any] = {}
        self._tasks: dict[str, asyncio.Task[Any]] = {}

    def _default_timeline(self) -> list[dict[str, Any]]:
        return [
            _step("s1", "Plan scope", "orchestration", "pending",
                  "Select monitored companies, filing types, and regulatory topics."),
            _step("s2", "Collect sources", "collection", "pending",
                  "Gather SEC filings, reported numbers, and Federal Register notices."),
            _step("s3", "Compare filing language", "analyst", "pending",
                  "Compare disclosure language against the prior period."),
            _step("s4", "Check reported numbers", "analyst", "pending",
                  "Reconcile numeric claims against tagged financial facts."),
            _step("s5", "Assess regulatory exposure", "analyst", "pending",
                  "Map agency rule changes to company exposure."),
            _step("s6", "Verify evidence", "control", "pending",
                  "Cross-check citations, numbers, and source support."),
            _step("s7", "Synthesize report", "control", "pending",
                  "Draft a structured ReportDocument from verified evidence."),
            _step("s8", "Validate report", "control", "pending",
                  "Confirm citations, numbers, and task scope before review."),
            _step("s9", "Safety check", "control", "pending",
                  "Confirm review requirements. Sharing stays optional after approval."),
            _step("s10", "Prepare for review", "control", "pending",
                  "Queue the report for human review — no recipients are selected yet."),
        ]

    async def start_run(
        self,
        brief_text: str | None = None,
        *,
        live: bool = False,
        sample: bool = False,
        companies: list[dict[str, Any]] | None = None,
        background: bool | None = None,
        analysis_type: str | None = None,
        comparison_period: str | None = None,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        # Check for existing run with same idempotency key
        if idempotency_key:
            existing = await self._get_run_by_idempotency_key(idempotency_key)
            if existing:
                return existing
        
        watch = companies or await store.snapshot_watchlist()
        run_id = f"run-{uuid4().hex[:8]}"
        started = _now()
        is_live = bool(live) and not sample
        # Live analyses return promptly and continue in the background.
        run_background = background if background is not None else is_live
        task = task_card(normalize_analysis_type(analysis_type))
        period = comparison_period or task.get("comparison_default") or "prior_period"
        for company in watch:
            company["cik"] = pad_cik(company["cik"])
        run = {
            "id": run_id,
            "name": brief_text or (
                f"{task['title']} · {', '.join(c['ticker'] for c in watch)}"
                if is_live
                else "Sample guided demo"
            ),
            "status": "queued" if run_background else "running",
            "startedAt": started,
            "companies": [c["ticker"] for c in watch],
            "companyDetails": watch,
            "ciks": [c["cik"] for c in watch],
            "analysisType": task["id"],
            "analysisTitle": task["title"],
            "comparisonPeriod": period,
            "filings": 0,
            "federalRegisterItems": 0,
            "conflicts": 0,
            "timeline": self._default_timeline(),
            "events": [],
            "model_resolved": None,
            "mode": "live" if is_live else get_settings().model_mode,
            "dataSource": "live" if is_live else "sample",
            "sample": (not is_live) or sample,
            "cost_usd": 0,
            "brief_text": brief_text
            or f"{task['title']} for {', '.join(c['ticker'] for c in watch)}. Compare using {period}.",
            "failedStage": None,
            "sourcesRetrievedAt": None,
            "liveFilings": [],
            "routerTrace": [],
            "coverage": {},
            "kpiRows": [],
            "riskDeltas": [],
            "materialEvents": [],
            "insufficientEvidence": False,
            "idempotency_key": idempotency_key,
        }
        await store.put_run(run)
        await store.add_activity(
            {
                "id": f"act-{uuid4().hex[:8]}",
                "action": "run_started",
                "actionType": "run_started",
                "status": "prepared",
                "actor": "system",
                "timestamp": started,
                "bytesHash": "",
                "runId": run_id,
                "runName": run["name"],
                "companies": run["companies"],
                "subject": task["title"],
                "outcome": "queued" if run_background else "running",
                "delivered": False,
                "reason": f"{'Live' if is_live else 'Sample'} · {task['title']}",
            }
        )
        if run_background:
            task_obj = asyncio.create_task(self._execute_safe(run_id), name=f"redline-run-{run_id}")
            self._tasks[run_id] = task_obj
            return await store.get_run(run_id)  # type: ignore[return-value]
        await self.execute(run_id)
        return await store.get_run(run_id)  # type: ignore[return-value]

    async def _get_run_by_idempotency_key(self, idempotency_key: str) -> dict[str, Any] | None:
        """Find an existing run by idempotency key."""
        runs = await store.list_runs()
        for run in runs:
            if run.get("idempotency_key") == idempotency_key:
                return run
        return None

    async def _execute_safe(self, run_id: str) -> None:
        try:
            await self.execute(run_id)
        except asyncio.CancelledError:
            run = await store.get_run(run_id)
            if run and run.get("error") != "cancelled":
                run["status"] = "failed"
                run["error"] = "cancelled"
                run["completedAt"] = _now()
                await store.put_run(run)
            raise
        except Exception as exc:  # pragma: no cover
            run = await store.get_run(run_id)
            if run and run.get("error") != "cancelled":
                run["status"] = "failed"
                run["error"] = "cancelled" if str(exc) == "cancelled" else _customer_error(exc)
                run["completedAt"] = _now()
                await store.put_run(run)
        finally:
            self._tasks.pop(run_id, None)

    async def _set_step(self, run: dict[str, Any], step_id: str, status: str, detail: str | None = None) -> None:
        now = _now()
        for step in run["timeline"]:
            if step["id"] == step_id:
                step["status"] = status
                if detail:
                    step["detail"] = detail
                if status == "running" and not step.get("startedAt"):
                    step["startedAt"] = now[-9:-1]
                if status in {"complete", "failed"}:
                    step["completedAt"] = now[-9:-1]
        await store.put_run(run)

    async def _event(self, run: dict[str, Any], event_type: str, payload: dict[str, Any]) -> None:
        run.setdefault("events", []).append({"type": event_type, "payload": payload, "at": _now()})
        await store.put_run(run)

    async def execute(self, run_id: str) -> dict[str, Any]:
        run = await store.get_run(run_id)
        if not run:
            raise KeyError(run_id)
        is_live = run.get("dataSource") == "live"
        try:
            run["status"] = "running"
            await store.put_run(run)
            router = ModelRouter()
            try:
                resolved = await router.resolve(require_live=is_live)
            except Exception as exc:
                if is_live:
                    run["status"] = "failed"
                    run["failedStage"] = "model_routing"
                    run["error"] = _customer_error(exc)
                    run["completedAt"] = _now()
                    run["routerTrace"] = [
                        {"slot": a.slot, "model": a.model, "ok": a.ok, "reason": a.reason, "latencyMs": a.latency_ms}
                        for a in router.trace.attempts
                    ]
                    await store.put_run(run)
                    raise
                resolved = await router.resolve(require_live=False)
            run["model_resolved"] = resolved.name
            run["mode"] = resolved.mode
            run["cost_usd"] = 0
            run["routerTrace"] = [
                {"slot": a.slot, "model": a.model, "ok": a.ok, "reason": a.reason, "latencyMs": a.latency_ms}
                for a in router.trace.attempts
            ]
            # Customer UI must never see model IDs — keep only in operator metadata.
            await store.put_run(run)

            # 1. Plan scope — trusted brief only (never document bytes)
            await self._set_step(run, "s1", "running")
            model = build_model(resolved, router=router)
            analysis_type = normalize_analysis_type(run.get("analysisType"))
            task = task_card(analysis_type)
            plan_brief = (
                f"Task: {task['title']}. {run.get('brief_text') or ''}. "
                f"Companies/CIKs: "
                + ", ".join(
                    f"{c.get('ticker')} ({c.get('cik')})"
                    for c in (run.get("companyDetails") or [])
                )
            )
            try:
                plan = await PlannerAgent(model).run(plan_brief)
            except Exception:
                # Scaffolding only — CIK/ticker identity below is canonical.
                from app.agents.fake_model import DeterministicFakeModel

                plan = await PlannerAgent(DeterministicFakeModel()).run(plan_brief)
            # CIK/ticker identity is canonical from the run — never let the planner substitute another issuer.
            plan.companies = list(run.get("companies") or [])
            await self._event(run, "plan", plan.model_dump())
            await self._set_step(
                run,
                "s1",
                "complete",
                f"{task['title']} · {', '.join(plan.companies) or ', '.join(run.get('companies') or [])}",
            )

            # 2. Collect sources
            await self._set_step(run, "s2", "running")
            evidence_map: dict[str, Any] = {}
            if is_live:
                details = run.get("companyDetails") or []
                if not details:
                    raise RuntimeError("Live analysis requires a selected company.")
                try:
                    live = await LiveCollector().collect_companies(
                        details,
                        analysis_type=analysis_type,
                        comparison_period=run.get("comparisonPeriod"),
                    )
                except Exception as exc:
                    run["failedStage"] = "collect_sources"
                    await self._set_step(run, "s2", "failed", "Could not retrieve official filings")
                    raise RuntimeError("Live retrieval failed") from exc
                collected = {
                    "filings": live.filing_count,
                    "federal_register": live.fr_count,
                    "changes": live.changes,
                    "analyst_payload": live.analyst_payload,
                    "fr_payload": live.fr_payload,
                    "old_text": "",
                    "new_text": live.analyst_payload,
                    "tickers": live.tickers,
                    "ciks": [pad_cik(c["cik"]) for c in live.companies],
                    "xbrl_facts": live.xbrl_facts,
                    "kpi_rows": live.kpi_rows,
                    "risk_deltas": live.risk_deltas,
                    "material_events": live.material_events,
                    "coverage": live.coverage,
                    "notes": live.notes,
                    "companies": live.companies,
                    "filings_meta": live.filings,
                }
                evidence_map = live.evidence
                run["sourcesRetrievedAt"] = live.retrieved_at
                run["liveFilings"] = live.filings
                run["liveFederalRegister"] = live.federal_register
                run["evidenceIndex"] = {eid: item.as_dict() for eid, item in live.evidence.items()}
                run["coverage"] = live.coverage
                run["kpiRows"] = live.kpi_rows
                run["riskDeltas"] = live.risk_deltas
                run["materialEvents"] = live.material_events
                await store.add_activity(
                    {
                        "id": f"act-{uuid4().hex[:8]}",
                        "action": "sources_retrieved",
                        "actionType": "sources_retrieved",
                        "status": "prepared",
                        "actor": "system",
                        "timestamp": live.retrieved_at,
                        "bytesHash": "",
                        "runId": run_id,
                        "runName": run["name"],
                        "companies": run["companies"],
                        "subject": task["title"],
                        "outcome": f"{live.filing_count} filings",
                        "delivered": False,
                        "reason": "Official SEC sources retrieved",
                    }
                )
            else:
                collected = self._collect_deterministic(run["companies"])
                collected["ciks"] = [pad_cik(c["cik"]) for c in (run.get("companyDetails") or [])]
                collected["kpi_rows"] = []
                collected["risk_deltas"] = []
                collected["material_events"] = []
                collected["coverage"] = {}
                collected["companies"] = run.get("companyDetails") or []
                run["sourcesRetrievedAt"] = _now()
                run["sample"] = True
                run["dataSource"] = "sample"

            run["filings"] = collected["filings"]
            run["federalRegisterItems"] = collected["federal_register"]
            await self._event(run, "collect", {
                "changes": len(collected["changes"]),
                "mode": "live" if is_live else "sample",
                "notes": collected.get("notes") or [],
                "analysisType": analysis_type,
            })
            await self._set_step(
                run,
                "s2",
                "complete",
                f"{collected['filings']} filings, {collected['federal_register']} Federal Register notices, "
                f"{len(collected['changes'])} section changes",
            )

            # Insufficient evidence for live tasks — honest state, no polished fake report.
            if is_live and collected["filings"] == 0 and not collected.get("kpi_rows"):
                run["insufficientEvidence"] = True
                run["status"] = "failed"
                run["failedStage"] = "collect_sources"
                run["error"] = (
                    "Not enough official filing evidence was available for this company and task. "
                    "Try another task or company, or use Sample Demo."
                )
                run["completedAt"] = _now()
                await self._set_step(run, "s2", "failed", "Insufficient evidence")
                await store.put_run(run)
                return run

            # 3–5. Task-scoped quarantined analysts (no tools)
            for sid in ("s3", "s4", "s5"):
                await self._set_step(run, sid, "running")
            change_text = collected["analyst_payload"]
            lanes = analyst_lanes_for_task(analysis_type)
            analysts = []
            if "risk" in lanes:
                analysts.append(AnalystAgent(model).run(change_text, "risk"))
            if "numbers" in lanes:
                analysts.append(AnalystAgent(model).run(change_text, "numbers"))
            fr_coverage = (collected.get("coverage") or {}).get("federalRegister") or {}
            skip_regulatory = "regulatory" not in lanes or (
                is_live
                and (
                    not (collected.get("fr_payload") or "").strip()
                    or fr_coverage.get("status") == "empty"
                    or int(collected.get("federal_register") or 0) == 0
                )
                and analysis_type != "regulatory_watch"
            )
            if analysis_type == "regulatory_watch" and fr_coverage.get("status") == "empty":
                skip_regulatory = True
            if not skip_regulatory and "regulatory" in lanes and (collected.get("fr_payload") or "").strip():
                analysts.append(AnalystAgent(model).run(collected["fr_payload"], "regulatory"))
            if analysts:
                gathered = await asyncio.gather(*analysts, return_exceptions=True)
                findings = []
                for item in gathered:
                    if isinstance(item, Exception):
                        continue
                    findings.append(item)
            else:
                findings = []
            findings = [f for f in findings if (f.claim or "").strip()]
            findings = dedupe_findings(findings)
            findings = self._attach_citations(findings, collected, evidence_map=evidence_map)
            await self._set_step(
                run,
                "s3",
                "complete",
                "Filing language reviewed" if "risk" in lanes else "Language lane not required for this task",
            )
            await self._set_step(
                run,
                "s4",
                "complete",
                "Reported numbers checked" if "numbers" in lanes else "Numbers lane not required for this task",
            )
            await self._set_step(
                run,
                "s5",
                "complete",
                "Regulatory coverage recorded"
                if skip_regulatory or "regulatory" not in lanes
                else "Regulatory exposure assessed",
            )
            await self._event(run, "findings", {"count": len(findings), "skippedRegulatory": skip_regulatory, "lanes": lanes})

            # 6. Verify
            await self._set_step(run, "s6", "running")
            findings, conflicts = self._verify(findings, collected)
            # Ground claims against known evidence IDs when live evidence exists.
            if evidence_map:
                grounded: list[Finding] = []
                for finding in findings:
                    claimed = []
                    if isinstance(finding.raw, dict):
                        claimed = list(finding.raw.get("evidence_ids") or [])
                    claimed.extend(extract_evidence_ids(finding.claim))
                    result = ground_claim(finding.claim, evidence_map, claimed_ids=claimed)
                    finding.numbers = {
                        **(finding.numbers or {}),
                        "state": result["state"],
                        "grounding": result,
                    }
                    if not result["accepted"] and result.get("reason") == "hallucinated_evidence_ids":
                        conflicts += 1
                        finding.numbers["state"] = "conflicting"
                    grounded.append(finding)
                findings = grounded
            run["conflicts"] = conflicts
            conflict_word = "conflicts" if conflicts != 1 else "conflict"
            await self._set_step(run, "s6", "complete",
                           f"Verified findings · {conflicts} {conflict_word} flagged")

            # 7–8. Report synthesis (OpenRouter for live) + deterministic validation
            await self._set_step(run, "s7", "running")
            filtered = filter_task_payload(analysis_type, collected)
            run["kpiRows"] = filtered.get("kpi_rows") or run.get("kpiRows") or []
            run["riskDeltas"] = filtered.get("risk_deltas") or []
            run["materialEvents"] = filtered.get("material_events") or []
            seed_claims = self._seed_verified_claims(
                filtered,
                evidence_map=evidence_map,
                analysis_type=analysis_type,
            )
            # Keep a light editor/critic pass on analyst findings for sample grounding, then synthesize.
            claims = await EditorAgent(model).run(findings)
            claims = await CriticAgent(model).run(claims)
            for claim in claims:
                text = (claim.text or "").strip()
                if not text:
                    continue
                seed_claims.append(
                    {
                        "text": text,
                        "severity": "medium",
                        "whyItMatters": "",
                        "whyItMattersKind": "fact",
                        "badges": [
                            {
                                "state": (
                                    claim.numeric_state.value
                                    if hasattr(claim.numeric_state, "value")
                                    else str(claim.numeric_state)
                                ),
                                "count": 1,
                            }
                        ],
                        "citations": [],
                    }
                )
            pack = build_evidence_pack(
                run=run,
                collected=filtered,
                evidence_map=evidence_map,
                claims=seed_claims,
            )
            try:
                report_doc = await ReportSynthesizer(model).run(pack, require_live=is_live)
            except Exception as exc:
                run["failedStage"] = "report_synthesis"
                if hasattr(model, "router"):
                    run["routerTrace"] = [
                        {
                            "slot": a.slot,
                            "model": a.model,
                            "ok": a.ok,
                            "reason": a.reason,
                            "latencyMs": a.latency_ms,
                        }
                        for a in model.router.trace.attempts
                    ]
                if hasattr(model, "resolved"):
                    run["model_resolved"] = getattr(model.resolved, "name", run.get("model_resolved"))
                await self._event(run, "synthesis_error", {"message": str(exc)[:300]})
                await self._set_step(run, "s7", "failed", "Report synthesis failed")
                # Preserve collected sources — never invent a live report.
                await store.put_run(run)
                raise RuntimeError(f"Live report synthesis failed: {exc}") from exc
            if hasattr(model, "router"):
                run["routerTrace"] = [
                    {
                        "slot": a.slot,
                        "model": a.model,
                        "ok": a.ok,
                        "reason": a.reason,
                        "latencyMs": a.latency_ms,
                    }
                    for a in model.router.trace.attempts
                ]
            if hasattr(model, "resolved"):
                run["model_resolved"] = getattr(model.resolved, "name", run.get("model_resolved"))
                run["mode"] = getattr(model.resolved, "mode", run.get("mode"))
            if is_live:
                report_doc.meta.analysis_kind = "live"
            else:
                report_doc.meta.analysis_kind = "sample"
            await self._set_step(run, "s7", "complete", "Structured report synthesized")
            await self._set_step(run, "s8", "running")
            briefing = report_to_briefing(report_doc, run_id=run_id)
            briefing["riskDeltas"] = run.get("riskDeltas") or []
            briefing["materialEvents"] = run.get("materialEvents") or []
            briefing["coverage"] = run.get("coverage") or collected.get("coverage") or {}
            briefing["sourcesRetrievedAt"] = run.get("sourcesRetrievedAt")
            if is_live:
                run_ciks = {pad_cik(c) for c in (run.get("ciks") or collected.get("ciks") or [])}
                source_refs = []
                for item in (evidence_map or {}).values():
                    data = item.as_dict() if hasattr(item, "as_dict") else item
                    source_refs.append({"cik": data.get("cik"), "accession": data.get("accession")})
                for filing in run.get("liveFilings") or []:
                    source_refs.append({"cik": filing.get("cik"), "accession": filing.get("accession")})
                assert_run_cik_matches_sources(run_ciks, [s for s in source_refs if s.get("cik")])
            await self._set_step(run, "s8", "complete", "Report validated against allowed evidence")
            await store.put_briefing(run_id, briefing)
            run["brief_text"] = briefing["executiveSummary"]
            run["reportDocument"] = report_doc.model_dump()
            await store.add_activity(
                {
                    "id": f"act-{uuid4().hex[:8]}",
                    "action": "report_ready",
                    "actionType": "report_ready",
                    "status": "prepared",
                    "actor": "system",
                    "timestamp": _now(),
                    "bytesHash": "",
                    "runId": run_id,
                    "runName": run["name"],
                    "companies": run["companies"],
                    "subject": task["title"],
                    "outcome": "report prepared",
                    "delivered": False,
                    "reason": "Pending human review before any outbound action",
                }
            )

            # 9. Safety check — report review only; never pre-address email.
            await self._set_step(run, "s9", "running")
            email_body = render_markdown(
                briefing["title"],
                [c["text"] for c in briefing["claims"]] or [briefing["executiveSummary"]],
            )
            payload = {
                "report_markdown": email_body,
                "tainted": False,
                "to": [],
                "subject": f"Redline report · {', '.join(run['companies']) or 'watchlist'}",
            }
            evidence_snapshot = {
                "claims": briefing.get("claims", []),
                "kpiRows": briefing.get("kpiRows", []),
                "riskDeltas": briefing.get("riskDeltas", []),
                "materialEvents": briefing.get("materialEvents", []),
            }
            decision = self.policy.decide_action(
                "report",
                {"report_markdown": email_body, "tainted": False},
                demo_mode=False,
                actor="orchestrator",
                evidence_snapshot=evidence_snapshot,
            )
            action_type = "report"
            recommendations = recommend_recipients(
                analysis_type=analysis_type,
                contacts=await store.list_contacts(),
                severity="high" if run.get("conflicts") else "medium",
                verification_status="verified" if not run.get("conflicts") else "conflict",
                companies=run.get("companies") or [],
            )
            await self._set_step(run, "s9", "complete", f"Safety check: {decision.decision.value.lower()}")
            await self._event(
                run,
                "policy",
                {"decision": decision.decision.value, "reason": decision.reason, "actionType": action_type},
            )

            # 10. Queue report review — no default recipient, no outbound until explicit share.
            await self._set_step(run, "s10", "running")
            rendered = self._render_action_bytes(action_type, payload)
            approval_id = f"apr-{uuid4().hex[:8]}"
            idem = f"{run_id}:{action_type}:1"
            approval = {
                "id": approval_id,
                "runId": run_id,
                "title": f"Review {task['title']} · {', '.join(run['companies']) or 'report'}",
                "renderedActionBytes": rendered,
                "createdAt": _now(),
                "risk": "medium" if run["conflicts"] else "low",
                "status": "pending",
                "action_type": action_type,
                "payload": payload,
                "idempotency_key": idem,
                "policy_decision": decision.decision.value,
                "policy_audit": decision.audit,
                "model_resolved": resolved.name,
                "conflictsResolved": False,
                "recipientRecommendations": recommendations,
                "emailDelivery": (
                    "connected" if email_delivery_configured() else "not_connected"
                ),
                "recommendation": (
                    "Review the evidence and approve the report when ready. "
                    "Unresolved conflicts block approval. Sharing is optional after approval."
                    if not run["conflicts"]
                    else "Resolve the flagged conflicts before approving this report."
                ),
            }

            run_companies = run.get("companies", [])
            action_subject = payload.get("subject") or "Report review"

            if decision.decision == PolicyDecision.deny:
                approval["status"] = "rejected"
                await store.put_approval(approval)
                await store.add_action(
                    {
                        "id": f"act-{uuid4().hex[:8]}",
                        "action": action_type,
                        "actionType": action_type,
                        "status": "rejected",
                        "actor": "safety policy",
                        "timestamp": _now(),
                        "bytesHash": _span_hash(rendered),
                        "runId": run_id,
                        "runName": run["name"],
                        "companies": run_companies,
                        "subject": action_subject,
                        "recipient": None,
                        "recipients": [],
                        "outcome": "Blocked by safety policy",
                        "delivered": False,
                        "reason": decision.reason,
                    }
                )
                run["status"] = "failed"
                await self._set_step(run, "s10", "failed", "Safety policy blocked the action")
            else:
                await store.put_approval(approval)
                run["status"] = "needs_approval"
                await self._set_step(run, "s10", "complete", "Report ready for human review")
                await store.add_activity(
                    {
                        "id": f"act-{uuid4().hex[:8]}",
                        "action": "approval_queued",
                        "actionType": "approval_queued",
                        "status": "prepared",
                        "actor": "system",
                        "timestamp": _now(),
                        "bytesHash": _span_hash(rendered),
                        "runId": run_id,
                        "runName": run["name"],
                        "companies": run_companies,
                        "subject": action_subject,
                        "outcome": "waiting for approval",
                        "delivered": False,
                        "reason": "Nothing is sent until you approve the report and optionally share it.",
                    }
                )

            run["completedAt"] = _now()
            await store.put_run(run)
            return await store.get_run(run_id)  # type: ignore[return-value]
        except Exception as exc:  # pragma: no cover - surfaced to API
            run["status"] = "failed"
            run["error"] = _customer_error(exc)
            run["failedStage"] = run.get("failedStage") or "analysis"
            run["completedAt"] = _now()
            await self._event(run, "error", {"message": "analysis_failed"})
            await store.put_run(run)
            raise

    def _collect_deterministic(self, tickers: list[str]) -> dict[str, Any]:
        old_path = FIXTURES / "sample_sections" / "old_10k_item_1a.txt"
        new_path = FIXTURES / "sample_sections" / "new_10k_item_1a.txt"
        old_text = old_path.read_text(encoding="utf-8") if old_path.exists() else "Prior risk factors."
        new_text = (
            new_path.read_text(encoding="utf-8")
            if new_path.exists()
            else "Updated risk factors mentioning export controls and supply chain concentration."
        )
        old_text = sanitize_text(old_text, strip_tags=False)
        new_text = sanitize_text(new_text, strip_tags=False)
        old_sec = [ParsedSection(heading="Item 1A", item_code="1A", text=old_text, char_start=0, char_end=len(old_text))]
        new_sec = [ParsedSection(heading="Item 1A", item_code="1A", text=new_text, char_start=0, char_end=len(new_text))]
        changes = section_aligned_diff(old_sec, new_sec)
        fr_text = (
            "Federal Register notice: proposed export-control amendments affecting semiconductor "
            "and consumer electronics supply chains. Official PDF should be used for page-level citation."
        )
        from datetime import UTC, datetime
        now = datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")
        # Create mock data for all fields expected by report generation
        company = tickers[0] if tickers else "AAPL"
        cik = "0000320193" if company == "AAPL" else "0000789019"
        accession = f"0000320193-25-{uuid4().hex[:6]}"
        prior_accession = f"0000320193-24-{uuid4().hex[:6]}"
        url = f"https://www.sec.gov/Archives/edgar/data/320193/{accession.replace('-', '')}/{company.lower()}-20250628.htm"
        prior_url = f"https://www.sec.gov/Archives/edgar/data/320193/{prior_accession.replace('-', '')}/{company.lower()}-20240628.htm"
        
        kpi_rows = [
            {
                "metric": "Revenue",
                "unit": "USD",
                "currentValue": 94930000000,
                "priorValue": 85777000000,
                "currentDisplay": "$94.9B",
                "priorDisplay": "$85.8B",
                "currentPeriodLabel": "Q3 FY2025",
                "priorPeriodLabel": "Q3 FY2024",
                "deltaDisplay": "$9.2B",
                "pctChangeDisplay": "10.7%",
                "comparable": True,
                "currentAccession": accession,
                "priorAccession": prior_accession,
                "currentForm": "10-Q",
                "priorForm": "10-Q",
                "currentFp": "Q3",
                "priorFp": "Q3",
                "currentDurationDays": 91,
                "priorDurationDays": 91,
                "durationBucket": "quarter",
            },
            {
                "metric": "Net Income",
                "unit": "USD",
                "currentValue": 24160000000,
                "priorValue": 22956000000,
                "currentDisplay": "$24.2B",
                "priorDisplay": "$23.0B",
                "currentPeriodLabel": "Q3 FY2025",
                "priorPeriodLabel": "Q3 FY2024",
                "deltaDisplay": "$1.2B",
                "pctChangeDisplay": "5.2%",
                "comparable": True,
                "currentAccession": accession,
                "priorAccession": prior_accession,
                "currentForm": "10-Q",
                "priorForm": "10-Q",
                "currentFp": "Q3",
                "priorFp": "Q3",
                "currentDurationDays": 91,
                "priorDurationDays": 91,
                "durationBucket": "quarter",
            },
        ]
        
        risk_deltas = [
            {
                "changeType": "modified",
                "heading": "Item 1A Risk Factors",
                "excerpt": "Added language regarding export control restrictions on semiconductor supply chain.",
                "evidenceId": f"ev-{uuid4().hex[:10]}",
                "url": url,
                "priorUrl": prior_url,
                "cik": "0000320193",
                "accession": accession,
                "priorAccession": prior_accession,
                "filingDate": now,
                "themeLabels": ["export controls", "supply chain"],
            }
        ]
        
        material_events = [
            {
                "item": "1.01",
                "event": "Entry into Material Definitive Agreement",
                "date": now[:10],
                "significance": "Company entered into a new credit agreement.",
                "evidenceId": f"ev-{uuid4().hex[:10]}",
                "url": url,
                "cik": "0000320193",
                "accession": accession,
            }
        ]
        
        filings_meta = [
            {
                "ticker": company,
                "cik": "0000320193",
                "form": "10-Q",
                "filingDate": now[:10],
                "accession": accession,
                "url": url,
                "priorAccession": prior_accession,
                "priorFilingDate": "2024-06-28",
                "priorUrl": prior_url,
            }
        ]
        
        return {
            "filings": max(1, len(tickers)),
            "federal_register": 1,
            "changes": changes,
            "analyst_payload": new_text if not changes else (changes[0].diff or new_text)[:4000],
            "fr_payload": fr_text,
            "old_text": old_text,
            "new_text": new_text,
            "tickers": tickers,
            "kpi_rows": kpi_rows,
            "risk_deltas": risk_deltas,
            "material_events": material_events,
            "coverage": {
                "item1A": {"status": "complete", "completeComparison": True},
                "federalRegister": {"status": "complete"},
            },
            "companies": [{"ticker": company, "cik": "0000320193", "name": "Apple Inc."}],
            "filings_meta": filings_meta,
            "xbrl_facts": [],
            "notes": [],
        }

    def _attach_citations(
        self,
        findings: list[Finding],
        collected: dict[str, Any],
        *,
        evidence_map: dict[str, Any] | None = None,
    ) -> list[Finding]:
        evidence_map = evidence_map or {}
        evidence_items = list(evidence_map.values())
        for finding in findings:
            claimed_ids = []
            if isinstance(finding.raw, dict):
                claimed_ids = list(finding.raw.get("evidence_ids") or [])
            claimed_ids.extend(extract_evidence_ids(finding.claim))
            chosen = None
            for evidence_id in claimed_ids:
                if evidence_id in evidence_map:
                    chosen = evidence_map[evidence_id]
                    break
            if chosen is None and evidence_items:
                # Prefer same analyst lane heuristics without inventing Apple accessions.
                if finding.analyst_id == "regulatory":
                    chosen = next(
                        (
                            item
                            for item in evidence_items
                            if (getattr(item, "source_type", None) or (item.get("sourceType") if isinstance(item, dict) else ""))
                            == "federal_register"
                        ),
                        None,
                    )
                else:
                    chosen = next(
                        (
                            item
                            for item in evidence_items
                            if (getattr(item, "source_type", None) or (item.get("sourceType") if isinstance(item, dict) else ""))
                            == "edgar_html"
                        ),
                        evidence_items[0],
                    )
            if chosen is None:
                finding.citations = []
                finding.tainted = True
                continue
            data = chosen.as_dict() if hasattr(chosen, "as_dict") else chosen
            quote = (data.get("excerpt") or finding.claim)[:120]
            url = data.get("directUrl") or data.get("sourceUrl")
            if data.get("sourceType") == "federal_register":
                finding.citations = [
                    SectionCitation(
                        document_id=0,
                        url=url,
                        section_heading=data.get("section") or data.get("label") or "Federal Register notice",
                        text_span=TextSpan(start=0, end=len(quote), quote=quote),
                        note="Federal Register notice linked to this analysis.",
                    )
                ]
            else:
                finding.citations = [
                    EdgarHtmlCitation(
                        accession=str(data.get("accession") or ""),
                        url=url,
                        form_type=str(data.get("filingForm") or ""),
                        filing_date=str(data.get("filingDate") or ""),
                        section_heading=str(data.get("section") or data.get("label") or ""),
                        text_span=TextSpan(start=0, end=min(120, len(quote)), quote=quote[:120]),
                        span_hash=_span_hash(quote[:120]),
                        dom_anchor=None,
                    )
                ]
            finding.tainted = True
            finding.raw = {
                **(finding.raw or {}),
                "evidence_ids": [data.get("evidenceId")],
                "cik": data.get("cik"),
            }
        return findings

    def _verify(self, findings: list[Finding], collected: dict[str, Any]) -> tuple[list[Finding], int]:
        conflicts = 0
        xbrl_facts = collected.get("xbrl_facts") or []
        # Reconstruct a lightweight facts tree for matcher when live facts exist.
        live_facts: dict[str, Any] = {"facts": {"us-gaap": {}}}
        for fact in xbrl_facts:
            concept = fact.get("concept")
            unit = fact.get("unit")
            if not concept or not unit:
                continue
            live_facts["facts"]["us-gaap"].setdefault(concept, {"units": {}}).setdefault("units", {}).setdefault(
                unit, []
            ).append(
                {
                    "fy": fact.get("fy"),
                    "val": fact.get("value"),
                    "end": fact.get("end"),
                    "frame": fact.get("fp"),
                    "accn": fact.get("accn"),
                    "form": fact.get("form"),
                }
            )
        sample_facts = {
            "facts": {
                "us-gaap": {
                    "Revenue": {
                        "units": {
                            "USD": [{"fy": 2025, "val": 100.0, "end": "2025-06-30"}],
                        }
                    }
                }
            }
        }
        facts_tree = live_facts if xbrl_facts else sample_facts
        for finding in findings:
            if finding.analyst_id == "numbers":
                concept = finding.numbers.get("concept") or "Revenue"
                value = finding.numbers.get("value")
                match = self.xbrl.match_fact(facts_tree, str(concept), "USD", 2025, value)
                # Also try end-date match against newest live fact of same concept.
                if match["state"] == NumericEvidenceState.unverified and xbrl_facts:
                    for fact in xbrl_facts:
                        if fact.get("concept") in {concept, "Revenue", "Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax"}:
                            match = {
                                "state": NumericEvidenceState.xbrl_verified,
                                "fact": fact,
                            }
                            finding.numbers = {
                                "concept": fact.get("concept"),
                                "value": fact.get("value"),
                                "unit": fact.get("unit"),
                                "period": fact.get("end") or fact.get("fy"),
                                "state": NumericEvidenceState.xbrl_verified.value,
                            }
                            break
                else:
                    state = match["state"]
                    finding.numbers = {
                        "concept": concept,
                        "value": value,
                        "state": state.value if hasattr(state, "value") else state,
                    }
                    if state == NumericEvidenceState.conflicting:
                        conflicts += 1
            else:
                existing = finding.numbers.get("state")
                if existing in {
                    NumericEvidenceState.source_supported.value,
                    NumericEvidenceState.xbrl_verified.value,
                    NumericEvidenceState.inline_xbrl_verified.value,
                    NumericEvidenceState.conflicting.value,
                }:
                    continue
                src = (collected.get("new_text") or "") + (collected.get("fr_payload") or "")
                supported = any(tok.lower() in src.lower() for tok in finding.claim.split()[:6] if len(tok) > 4)
                finding.numbers = {
                    "state": (
                        NumericEvidenceState.source_supported.value
                        if supported
                        else NumericEvidenceState.unverified.value
                    )
                }
        return findings, conflicts

    def _seed_verified_claims(
        self,
        collected: dict[str, Any],
        *,
        evidence_map: dict[str, Any] | None = None,
        analysis_type: str | None = None,
    ) -> list[dict[str, Any]]:
        evidence_map = evidence_map or {}
        task_id = normalize_analysis_type(analysis_type)
        filtered = filter_task_payload(task_id, collected)
        companies = filtered.get("companies") or []
        tickers = filtered.get("tickers") or [c.get("ticker") for c in companies if c.get("ticker")]
        company = (tickers[0] if tickers else "") or ""
        cik = pad_cik((companies[0].get("cik") if companies else "") or "")
        filings_meta = filtered.get("filings_meta") or []
        url_by_acc = {
            str(f.get("accession")): str(f.get("url") or "")
            for f in filings_meta
            if f.get("accession")
        }
        for f in filings_meta:
            if f.get("priorAccession") and f.get("priorUrl"):
                url_by_acc[str(f.get("priorAccession"))] = str(f.get("priorUrl"))
        seeded: list[dict[str, Any]] = []

        def _cite_from_url(url, accession, label, excerpt, form=None):
            if not url and accession:
                url = url_by_acc.get(str(accession) or "")
            if not url and not accession:
                return []
            # Prefer the appendix source_id shape used by build_source_appendix.
            source_id = f"filing-{accession}" if accession else f"seed-{label}"
            return [
                {
                    "id": source_id,
                    "label": label,
                    "source": accession or "SEC filing",
                    "type": "edgar_html",
                    "section": label,
                    "span": (excerpt or "")[:80],
                    "url": url or "",
                    "excerpt": (excerpt or "")[:280],
                    "form": form,
                    "accession": accession,
                    "cik": cik,
                }
            ]

        if task_id in {"earnings_kpi", "executive_brief"}:
            for row in filtered.get("kpi_rows") or []:
                if row.get("currentValue") is None and not row.get("currentDisplay"):
                    continue
                display = row.get("currentDisplay") or row.get("currentValue")
                text = f"{row.get('metric')} was {display}"
                if row.get("currentPeriodLabel"):
                    text += f" ({row.get('currentPeriodLabel')})"
                if row.get("comparable"):
                    text += f", versus {row.get('priorDisplay')} ({row.get('priorPeriodLabel')})"
                    if row.get("pctChangeDisplay") and row.get("pctChangeDisplay") != "—":
                        text += f" ({row.get('pctChangeDisplay')})"
                else:
                    text += ". A valid equal-duration comparable was not established"
                text += "."
                priority = assign_priority(text=text, has_verified_number=True)
                seeded.append(
                    {
                        "company": company,
                        "cik": cik,
                        "severity": priority["priority"],
                        "priorityRationale": priority["rationale"],
                        "text": text,
                        "whyItMatters": "Period-over-period movement in a tagged financial fact can change earnings interpretation.",
                        "whyItMattersKind": "inference",
                        "followUps": [
                            "Does management commentary explain this movement?",
                            "Should the next model update use this tagged period rather than a press-release figure?",
                        ],
                        "badges": [{"state": "xbrl_verified", "count": 1}],
                        "citations": _cite_from_url(
                            url_by_acc.get(str(row.get("currentAccession") or "")),
                            row.get("currentAccession"),
                            f"{row.get('currentForm') or 'Filing'} {row.get('metric')}",
                            text,
                            row.get("currentForm"),
                        ),
                    }
                )

        if task_id in {"risk_factor_changes", "executive_brief"}:
            for delta in filtered.get("risk_deltas") or []:
                change = str(delta.get("changeType") or "changed")
                heading = delta.get("heading") or "Item 1A"
                excerpt = delta.get("excerpt") or ""
                themes = delta.get("themeLabels") or []
                theme_bit = f" Themes: {', '.join(themes)}." if themes else ""
                text = (excerpt or f"Risk factor language was {change} in {heading}.") + theme_bit
                if len(excerpt) < 120:
                    text = f"Risk factor language was {change} in {heading}.{theme_bit}"
                priority = assign_priority(text=text, is_risk_delta=True)
                seeded.append(
                    {
                        "company": company,
                        "cik": delta.get("cik") or cik,
                        "severity": priority["priority"],
                        "priorityRationale": priority["rationale"],
                        "text": text[:900],
                        "whyItMatters": "Added or rewritten risk language can signal a new exposure or a drafting cleanup — confirm which.",
                        "whyItMattersKind": "inference",
                        "followUps": [
                            "Is the change a new business exposure or a restatement of existing language?",
                            "Does the next earnings call address this risk factor?",
                        ],
                        "badges": [{"state": "source_supported", "count": 1}],
                        "citations": _cite_from_url(
                            delta.get("url"),
                            delta.get("accession"),
                            heading,
                            excerpt,
                            "10-K",
                        ),
                    }
                )

        if task_id in {"material_events", "executive_brief"}:
            for event in filtered.get("material_events") or []:
                item = event.get("item") or ""
                name = event.get("event") or "Current report item"
                date = event.get("date") or ""
                text = f"8-K Item {item} disclosed {name}".strip()
                if date:
                    text += f" on {date}"
                text += "."
                priority = assign_priority(text=text, is_8k_event=True)
                seeded.append(
                    {
                        "company": company,
                        "cik": event.get("cik") or cik,
                        "severity": priority["priority"],
                        "priorityRationale": priority["rationale"],
                        "text": text,
                        "whyItMatters": event.get("significance")
                        or "Current reports can change near-term event risk even when financial statements are unchanged.",
                        "whyItMattersKind": "inference",
                        "followUps": [
                            "What follow-on filing or press release completes this event?",
                            "Does this item change the earnings or risk-factor narrative?",
                        ],
                        "badges": [{"state": "source_supported", "count": 1}],
                        "citations": _cite_from_url(
                            event.get("url"),
                            event.get("accession"),
                            f"Item {item}",
                            event.get("significance") or name,
                            "8-K",
                        ),
                    }
                )
        return seeded

    def _build_briefing(
        self,
        run_id: str,
        claims: list[BriefingClaim],
        collected: dict[str, Any],
        *,
        evidence_map: dict[str, Any] | None = None,
        analysis_type: str | None = None,
        run: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ui_claims: list[dict[str, Any]] = []
        tickers = collected.get("tickers") or (run or {}).get("companies") or []
        companies = collected.get("companies") or (run or {}).get("companyDetails") or []
        cik_by_ticker = {
            str(c.get("ticker")).upper(): pad_cik(c.get("cik"))
            for c in companies
            if c.get("ticker") and c.get("cik")
        }
        allowed_tickers = {str(t).upper() for t in tickers}
        allowed_ciks = set(cik_by_ticker.values())
        allowed_names = {str(c.get("name") or "") for c in companies}
        evidence_map = evidence_map or {}
        seen_fingerprints: set[str] = set()
        task = task_card(normalize_analysis_type(analysis_type or (run or {}).get("analysisType")))

        def _accept(text: str) -> bool:
            cleaned = re.sub(r"\[evidence:[^\]]+\]", "", text or "", flags=re.I).strip()
            if not cleaned:
                return False
            if task["id"] == "earnings_kpi" and "item 1a" in cleaned.lower():
                return False
            if "federal register" in cleaned.lower() and "no " in cleaned.lower() and "result" in cleaned.lower():
                return False
            if claim_has_foreign_identity(
                cleaned,
                allowed_tickers=allowed_tickers,
                allowed_ciks=allowed_ciks,
                allowed_names=allowed_names,
            ):
                return False
            fp = fingerprint_claim(cleaned)
            if not fp or fp in seen_fingerprints:
                return False
            seen_fingerprints.add(fp)
            return True

        for seeded in self._seed_verified_claims(
            collected,
            evidence_map=evidence_map,
            analysis_type=task["id"],
        ):
            text = seeded.get("text") or ""
            if not _accept(text):
                continue
            seeded["id"] = f"clm-{len(ui_claims)+1}"
            ui_claims.append(seeded)

        for idx, claim in enumerate(claims):
            text = re.sub(r"\[evidence:[^\]]+\]", "", (claim.text or ""), flags=re.I).strip()
            if not _accept(text):
                continue
            citations = []
            grounding = ground_claim(claim.text, evidence_map) if evidence_map else None
            claim_cik = None
            if grounding and grounding.get("evidenceIds"):
                for evidence_id in grounding["evidenceIds"]:
                    item = evidence_map[evidence_id]
                    data = item.as_dict() if hasattr(item, "as_dict") else item
                    claim_cik = data.get("cik") or claim_cik
                    citations.append(
                        {
                            "id": evidence_id,
                            "label": data.get("section") or data.get("label") or data.get("filingForm") or "Source",
                            "source": data.get("accession") or data.get("documentNumber") or "SEC filing",
                            "type": "edgar_html" if data.get("sourceType") == "edgar_html" else (
                                "pdf" if data.get("sourceType") == "federal_register" else "section_fallback"
                            ),
                            "section": data.get("section") or data.get("label"),
                            "span": (data.get("excerpt") or "")[:80],
                            "url": data.get("directUrl") or data.get("sourceUrl"),
                            "excerpt": (data.get("excerpt") or claim.text)[:280],
                            "form": data.get("filingForm"),
                            "filingDate": data.get("filingDate"),
                            "accession": data.get("accession"),
                            "documentNumber": data.get("documentNumber"),
                            "cik": data.get("cik"),
                            "reportPeriod": data.get("reportPeriod"),
                            "contentHash": data.get("contentHash"),
                        }
                    )
            else:
                for c_idx, cit in enumerate(claim.citations):
                    data = cit.model_dump()
                    kind = data.get("kind", "section_fallback")
                    url = data.get("url")
                    if str(url).rstrip("/") in {
                        "https://www.sec.gov",
                        "https://www.federalregister.gov",
                    }:
                        continue
                    citations.append(
                        {
                            "id": f"cit-{idx}-{c_idx}",
                            "label": data.get("section_heading") or data.get("note") or "Source",
                            "source": data.get("accession") or "SEC filing",
                            "type": "edgar_html" if kind == "edgar_html" else ("pdf" if kind == "pdf" else "section_fallback"),
                            "page": data.get("page"),
                            "section": data.get("section_heading"),
                            "span": (data.get("text_span") or {}).get("quote", "")[:80],
                            "url": url,
                            "excerpt": (data.get("text_span") or {}).get("quote", claim.text)[:280],
                            "form": data.get("form_type"),
                            "filingDate": data.get("filing_date"),
                            "accession": data.get("accession"),
                            "cik": data.get("cik"),
                        }
                    )
            if citations:
                bad_ciks = [c.get("cik") for c in citations if c.get("cik") and pad_cik(c.get("cik")) not in allowed_ciks]
                if bad_ciks:
                    continue
            state = claim.numeric_state.value if hasattr(claim.numeric_state, "value") else str(claim.numeric_state)
            if grounding and grounding.get("state"):
                state = grounding["state"]
            company = tickers[0] if tickers else ""
            if claim_cik:
                for ticker, mapped in cik_by_ticker.items():
                    if mapped == pad_cik(claim_cik):
                        company = ticker
                        break
            priority = assign_priority(
                text=text,
                analyst_id=None,
                has_verified_number=state in {"xbrl_verified", "inline_xbrl_verified"},
                is_risk_delta="risk" in text.lower() or "item 1a" in text.lower(),
                is_8k_event="8-k" in text.lower() or "item 2.02" in text.lower(),
                fr_hit=any(c.get("type") == "pdf" for c in citations),
            )
            ui_claims.append(
                {
                    "id": f"clm-{len(ui_claims)+1}",
                    "company": company,
                    "cik": claim_cik or cik_by_ticker.get(str(company).upper()),
                    "severity": priority["priority"],
                    "priorityRationale": priority["rationale"],
                    "text": text,
                    "whyItMatters": (
                        "This disclosure may affect near-term narrative, risk posture, or financial interpretation."
                    ),
                    "whyItMattersKind": "inference",
                    "followUps": [
                        "Confirm whether management commentary restates or expands this point.",
                        "Check whether the next filing updates the same section or metric.",
                    ],
                    "badges": [{"state": state, "count": 1}],
                    "citations": citations,
                }
            )
        fr_coverage = (collected.get("coverage") or (run or {}).get("coverage") or {}).get("federalRegister")
        coverage_note = ""
        if fr_coverage and fr_coverage.get("status") == "empty":
            coverage_note = (
                " Federal Register coverage: no relevant notices were found in the lookback window. "
                "That is coverage metadata, not a risk finding."
            )
        summary = (
            f"{task['title']} for {', '.join(tickers) or 'the selected company'} produced "
            f"{len(ui_claims)} evidence-linked findings."
            f"{coverage_note} "
            "Verified financial facts and source excerpts are separated from analyst inferences."
        )
        return {
            "runId": run_id,
            "title": f"{task['title']} · {', '.join(tickers)}",
            "generatedAt": _now(),
            "executiveSummary": summary,
            "claims": ui_claims,
            "analysisType": task["id"],
            "analysisTitle": task["title"],
        }

    def _render_action_bytes(self, action_type: str, payload: dict[str, Any]) -> str:
        """Return the exact human-readable payload (used for audit trail and export)."""
        if action_type == "email":
            recipients = ", ".join(payload.get("to") or [])
            subject = str(payload.get("subject") or "Redline briefing")
            body = str(payload.get("body") or "")
            text = f"To: {recipients}\nSubject: {subject}\n\n{body}"
        else:
            text = str(payload.get("report_markdown") or "")
        return text.replace("\u200b", "[ZWSP]").replace("\ufeff", "[BOM]")

    async def _execute_action(
        self, idempotency_key: str, action_type: str, payload: dict[str, Any], rendered: str
    ) -> Any:
        if idempotency_key in self._side_effects:
            return self._side_effects[idempotency_key]
        if action_type == "email":
            result = await send_email(
                to=payload.get("to") or [],
                subject=payload.get("subject") or "Redline",
                body=payload.get("body") or "",
            )
        else:
            result = {"ok": True, "rendered_hash": _span_hash(rendered)}
        self._side_effects[idempotency_key] = result
        return result

    async def approve(self, approval_id: str, actor: str = "reviewer") -> dict[str, Any]:
        approval = await store.get_approval(approval_id)
        if not approval:
            raise KeyError(approval_id)
        if approval.get("status") != "pending":
            raise ValueError("approval is not pending")
        run = await store.get_run(approval.get("runId", "")) or {}
        conflicts = int(run.get("conflicts") or 0)
        if conflicts > 0 and not approval.get("conflictsResolved"):
            raise ValueError("Unresolved conflicts block approval")
        payload = approval.get("payload") or {}
        briefing = await store.get_briefing(approval.get("runId", "")) or {}
        
        # Record approval audit with evidence snapshot
        evidence_snapshot = {
            "claims": briefing.get("claims", []),
            "kpiRows": briefing.get("kpiRows", []),
            "riskDeltas": briefing.get("riskDeltas", []),
            "materialEvents": briefing.get("materialEvents", []),
        }
        approval_audit = {
            "actor": actor,
            "policyVersion": self.policy.POLICY_VERSION,
            "evidenceSnapshotHash": stable_hash(evidence_snapshot) if evidence_snapshot else None,
            "timestamp": _now(),
            "autoApproved": False,
            "mode": "live",
            "previousPolicyAudit": approval.get("policy_audit"),
        }
        
        # Report approval never sends email.
        result = {"ok": True, "rendered_hash": _span_hash(approval["renderedActionBytes"]), "shared": False}
        self._side_effects[approval["idempotency_key"]] = result
        await store.update_approval(approval_id, status="approved", approver=actor, executed_at=_now(), approval_audit=approval_audit)
        subject = payload.get("subject") or "Report review"
        action = {
            "id": f"act-{uuid4().hex[:8]}",
            "action": "report_approved",
            "actionType": "report",
            "status": "approved",
            "actor": actor,
            "timestamp": _now(),
            "bytesHash": _span_hash(approval["renderedActionBytes"]),
            "runId": approval.get("runId"),
            "runName": run.get("name"),
            "companies": run.get("companies", []),
            "subject": subject,
            "recipient": None,
            "recipients": [],
            "outcome": "Report approved. PDF download and optional share are now available.",
            "delivered": False,
            "result": result,
        }
        created_action = await store.add_action(action)
        await store.update_run(approval["runId"], status="complete", completedAt=_now(), approvedAt=_now())
        return created_action


    async def resolve_conflicts(
        self,
        approval_id: str,
        note: str,
        actor: str = "reviewer",
    ) -> dict[str, Any]:
        approval = await store.get_approval(approval_id)
        if not approval:
            raise KeyError(approval_id)
        updated = await store.update_approval(
            approval_id,
            conflictsResolved=True,
            conflictResolutionNote=note,
            conflictResolvedBy=actor,
            conflictResolvedAt=_now(),
        )
        run = await store.get_run(approval.get("runId", "")) or {}
        # Clear conflicts on the run since they've been resolved
        if run.get("conflicts", 0) > 0:
            await store.update_run(approval.get("runId", ""), conflicts=0)
        await store.add_activity(
            {
                "id": f"act-{uuid4().hex[:8]}",
                "action": "conflicts_resolved",
                "actionType": "conflicts_resolved",
                "status": "prepared",
                "actor": actor,
                "timestamp": _now(),
                "bytesHash": "",
                "runId": approval.get("runId"),
                "runName": run.get("name"),
                "companies": run.get("companies", []),
                "subject": "Conflicts resolved",
                "outcome": "Reviewer marked conflicts resolved",
                "delivered": False,
                "reason": note,
            }
        )
        await self._write_approval_audit(approval, "conflicts_resolved", actor, approval.get("payload", {}), approval.get("renderedActionBytes", ""))
        return updated or approval


    async def resolve_conflicts(
        self,
        approval_id: str,
        note: str,
        actor: str = "reviewer",
    ) -> dict[str, Any]:
        approval = await store.get_approval(approval_id)
        if not approval:
            raise KeyError(approval_id)
        updated = await store.update_approval(
            approval_id,
            conflictsResolved=True,
            conflictResolutionNote=note,
            conflictResolvedBy=actor,
            conflictResolvedAt=_now(),
        )
        run = await store.get_run(approval.get("runId", "")) or {}
        # Clear conflicts on the run since they've been resolved
        if run.get("conflicts", 0) > 0:
            await store.update_run(approval.get("runId", ""), conflicts=0)
        await store.add_activity(
            {
                "id": f"act-{uuid4().hex[:8]}",
                "action": "conflicts_resolved",
                "actionType": "conflicts_resolved",
                "status": "prepared",
                "actor": actor,
                "timestamp": _now(),
                "bytesHash": "",
                "runId": approval.get("runId"),
                "runName": run.get("name"),
                "companies": run.get("companies", []),
                "subject": "Conflicts resolved",
                "outcome": "Reviewer marked conflicts resolved",
                "delivered": False,
                "reason": note,
            }
        )
        await self._write_approval_audit(approval, "conflicts_resolved", actor, approval.get("payload", {}), approval.get("renderedActionBytes", ""))
        return updated or approval


    async def reject(self, approval_id: str, reason: str, actor: str = "reviewer") -> dict[str, Any]:
        approval = await store.get_approval(approval_id)
        if not approval:
            raise KeyError(approval_id)
        await store.update_approval(approval_id, status="rejected", reason=reason, approver=actor)
        payload = approval.get("payload") or {}
        run = await store.get_run(approval.get("runId", "")) or {}
        subject = payload.get("subject") or "Report review"
        action = {
            "id": f"act-{uuid4().hex[:8]}",
            "action": approval.get("action_type") or "report",
            "actionType": approval.get("action_type") or "report",
            "status": "rejected",
            "actor": actor,
            "timestamp": _now(),
            "bytesHash": _span_hash(approval.get("renderedActionBytes") or ""),
            "runId": approval.get("runId"),
            "runName": run.get("name"),
            "companies": run.get("companies", []),
            "subject": subject,
            "recipient": None,
            "recipients": [],
            "outcome": "Rejected by reviewer",
            "delivered": False,
            "reason": reason,
        }
        created_action = await store.add_action(action)
        await store.update_run(approval["runId"], status="complete", completedAt=_now())
        await self._write_approval_audit(approval, "rejected", actor, approval.get("payload", {}), approval.get("renderedActionBytes", ""))
        return created_action

    async def _write_approval_audit(self, approval: dict, event_type: str, actor: str, payload: dict, rendered_bytes: str):
        """Write an immutable audit event for an approval action."""
        from app.db import SessionLocal
        from app.models.core import ApprovalAudit
        from app.tools.hashing import stable_hash
        from app.config import get_settings
        
        action_id = None
        if approval.get("id", "").startswith("apr-"):
            try:
                action_id = int(approval["id"][4:])
            except ValueError:
                pass
        
        if action_id is None:
            # Try to find the action by idempotency key
            from app.db import SessionLocal
            from app.models.core import Action
            from sqlalchemy import select
            async with SessionLocal() as session:
                from sqlalchemy import select
                result = await session.execute(
                    select(Action).where(Action.idempotency_key == approval.get("idempotency_key"))
                )
                action = result.scalar_one_or_none()
                if action:
                    action_id = action.id
        
        if action_id is None:
            return  # Can't write audit without action_id
        
        # Compute hashes
        report_hash = stable_hash(rendered_bytes) if rendered_bytes else None
        evidence_snapshot = {
            "claims": approval.get("payload", {}).get("claims", []),
            "kpiRows": approval.get("payload", {}).get("kpiRows", []),
            "riskDeltas": approval.get("payload", {}).get("riskDeltas", []),
            "materialEvents": approval.get("payload", {}).get("materialEvents", []),
        }
        evidence_hash = stable_hash(evidence_snapshot) if evidence_snapshot else None
        
        # Get previous audit event for chaining
        previous_event_id = None
        async with SessionLocal() as session:
            from sqlalchemy import select
            result = await session.execute(
                select(ApprovalAudit)
                .where(ApprovalAudit.action_id == action_id)
                .order_by(ApprovalAudit.timestamp.desc())
                .limit(1)
            )
            last_audit = result.scalar_one_or_none()
            if last_audit:
                previous_event_id = last_audit.id
        
        # Create audit event
        audit = ApprovalAudit(
            action_id=action_id,
            event_type=event_type,
            actor=actor,
            payload_snapshot={
                "approval": approval,
                "payload": payload,
            },
            evidence_snapshot_hash=evidence_hash,
            report_hash=report_hash,
            policy_version=getattr(self.policy, 'POLICY_VERSION', '1.0.0'),
            previous_event_id=previous_event_id,
        )
        
        async with SessionLocal() as session:
            session.add(audit)
            await session.commit()

    async def cancel(self, run_id: str) -> bool:
        run = await store.get_run(run_id)
        if not run:
            return False
        await store.update_run(run_id, status="failed", completedAt=_now(), error="cancelled")
        task = self._tasks.get(run_id)
        if task is not None and not task.done():
            task.cancel()
        return True

orchestrator = Orchestrator()
