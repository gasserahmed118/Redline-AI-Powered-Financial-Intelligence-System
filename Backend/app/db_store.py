"""Database-backed application store using SQLAlchemy."""

from __future__ import annotations

import json
from copy import deepcopy
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import select, func, delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import SessionLocal
from app.models.core import (
    Company,
    WatchlistItem,
    Contact,
    Run,
    Event,
    Finding,
    BriefingClaim,
    Action,
)


def _now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _company_to_dict(company: Company, item: WatchlistItem | None = None) -> dict[str, Any]:
    return {
        "id": f"cmp-{company.id}",
        "ticker": company.ticker,
        "cik": company.cik,
        "name": company.name,
        "addedAt": item.notes if item and item.notes else _now(),
    }


def _contact_to_dict(contact: Contact) -> dict[str, Any]:
    return {
        "id": f"ct-{contact.id}",
        "name": contact.name or "",
        "email": contact.email,
        "organization": contact.name or "",
        "department": "",
        "role": "",
        "allowlisted": contact.allowlisted,
    }


def _run_to_dict(run: Run, events: list[Event] | None = None) -> dict[str, Any]:
    watchlist_snapshot = run.watchlist_snapshot or {}
    companies = watchlist_snapshot.get("companies", [])
    return {
        "id": run.run_id,
        "name": run.brief_text or "Unnamed run",
        "status": run.status,
        "startedAt": run.created_at.isoformat().replace("+00:00", "Z") if run.created_at else _now(),
        "completedAt": run.updated_at.isoformat().replace("+00:00", "Z") if run.updated_at and run.status in {"completed", "failed", "needs_approval"} else None,
        "companies": [c.get("ticker", "") for c in companies],
        "companyDetails": companies,
        "ciks": [c.get("cik", "") for c in companies],
        "analysisType": (run.plan or {}).get("analysis_type", "executive_brief"),
        "analysisTitle": (run.plan or {}).get("analysis_title", "Executive Filing Brief"),
        "comparisonPeriod": (run.plan or {}).get("comparison_period", "prior_period"),
        "filings": 0,
        "federalRegisterItems": 0,
        "conflicts": run.conflicts,
        "timeline": run.timeline or [],
        "events": [{"type": e.event_type, "payload": e.payload, "at": e.created_at.isoformat().replace("+00:00", "Z")} for e in (events or [])],
        "model_resolved": run.model_resolved,
        "mode": run.mode,
        "dataSource": "live" if run.mode == "live" else "sample",
        "sample": run.mode != "live",
        "cost_usd": 0,
        "brief_text": run.brief_text,
        "failedStage": None,
        "sourcesRetrievedAt": None,
        "liveFilings": [],
        "routerTrace": [],
        "coverage": {},
        "kpiRows": [],
        "riskDeltas": [],
        "materialEvents": [],
        "insufficientEvidence": False,
        "error": run.error,
    }


def _approval_to_dict(action: Action) -> dict[str, Any]:
    payload = action.payload or {}
    approval_audit = payload.get("_approval_audit") if isinstance(payload, dict) else None
    run_id_str = payload.get("_run_id_str", f"run-{action.run_id}")
    return {
        "id": f"apr-{action.id}",
        "runId": run_id_str,
        "title": payload.get("subject", "Review Report"),
        "renderedActionBytes": action.rendered_bytes or "",
        "createdAt": action.created_at.isoformat().replace("+00:00", "Z") if action.created_at else _now(),
        "risk": "medium",
        "status": action.status,
        "action_type": action.action_type,
        "payload": payload,
        "idempotency_key": action.idempotency_key,
        "policy_decision": action.policy_decision,
        "policy_audit": payload.get("_approval_audit"),
        "conflictsResolved": False,
        "recommendation": "Review the evidence and approve the report when ready.",
        "emailDelivery": "not_connected",
    }


def _action_to_dict(action: Action) -> dict[str, Any]:
    payload = action.payload or {}
    return {
        "id": f"act-{action.id}",
        "action": action.action_type,
        "actionType": action.action_type,
        "status": action.status,
        "actor": action.approver or "system",
        "timestamp": action.created_at.isoformat().replace("+00:00", "Z") if action.created_at else _now(),
        "bytesHash": "",
        "runId": f"run-{action.run_id}",
        "runName": payload.get("subject", ""),
        "companies": [],
        "subject": payload.get("subject", ""),
        "recipient": payload.get("to", [None])[0] if payload.get("to") else None,
        "recipients": payload.get("to", []),
        "outcome": action.status,
        "delivered": action.status == "sent",
        "reason": action.policy_decision or "",
    }


class DbStore:
    def __init__(self) -> None:
        self._initialized = False

    async def _ensure_initialized(self) -> None:
        if self._initialized:
            return
        # Ensure core tables exist (for test threads that may not have run migrations).
        # Only create tables actually used by the API/store layer to avoid JSONB issues.
        from app.db import engine
        from app.models.core import (
            Base, Company, WatchlistItem, Contact,
            Run, Event, BriefingClaim, Action
        )
        async with engine.begin() as conn:
            await conn.run_sync(
                lambda sync_conn: Base.metadata.create_all(
                    sync_conn,
                    tables=[
                        Company.__table__,
                        WatchlistItem.__table__,
                        Contact.__table__,
                        Run.__table__,
                        Event.__table__,
                        BriefingClaim.__table__,
                        Action.__table__,
                    ]
                )
            )
        async with SessionLocal() as session:
            await self._seed_if_empty(session)
        self._initialized = True

    async def _seed_if_empty(self, session: AsyncSession) -> None:
        from app.models.core import Company, WatchlistItem, Contact
        result = await session.execute(select(func.count(Company.id)))
        if result.scalar() > 0:
            return

        companies_data = [
            {"ticker": "AAPL", "cik": "0000320193", "name": "Apple Inc."},
            {"ticker": "MSFT", "cik": "0000789019", "name": "Microsoft Corporation"},
            {"ticker": "NVDA", "cik": "0001045810", "name": "NVIDIA Corporation"},
        ]
        for c in companies_data:
            company = Company(**c)
            session.add(company)
            await session.flush()
            watchlist = WatchlistItem(company_id=company.id, active=True, notes=_now())
            session.add(watchlist)

        contacts_data = [
            {"name": "Alex Morgan", "email": "alex.morgan@example.com", "allowlisted": True},
            {"name": "Jordan Lee", "email": "jordan.lee@example.com", "allowlisted": True},
        ]
        for c in contacts_data:
            session.add(Contact(**c))

        await session.commit()

    async def snapshot_watchlist(self) -> list[dict[str, Any]]:
        await self._ensure_initialized()
        async with SessionLocal() as session:
            result = await session.execute(
                select(Company, WatchlistItem)
                .join(WatchlistItem, WatchlistItem.company_id == Company.id)
                .where(WatchlistItem.active == True)
            )
            return [_company_to_dict(c, w) for c, w in result.all()]

    async def list_companies(self) -> list[dict[str, Any]]:
        return await self.snapshot_watchlist()

    async def find_company_by_ticker(self, ticker: str) -> dict[str, Any] | None:
        await self._ensure_initialized()
        async with SessionLocal() as session:
            result = await session.execute(
                select(Company, WatchlistItem)
                .join(WatchlistItem, WatchlistItem.company_id == Company.id)
                .where(Company.ticker == ticker.strip().upper())
                .where(WatchlistItem.active == True)
            )
            row = result.first()
            return _company_to_dict(row[0], row[1]) if row else None

    async def add_company(self, ticker: str, cik: str, name: str) -> dict[str, Any]:
        await self._ensure_initialized()
        async with SessionLocal() as session:
            ticker_upper = ticker.strip().upper()
            existing = await session.execute(
                select(Company, WatchlistItem)
                .join(WatchlistItem, WatchlistItem.company_id == Company.id)
                .where(Company.ticker == ticker_upper)
                .where(WatchlistItem.active == True)
            )
            row = existing.first()
            if row:
                return _company_to_dict(row[0], row[1])

            company = Company(ticker=ticker_upper, cik=cik, name=name)
            session.add(company)
            await session.flush()
            watchlist = WatchlistItem(company_id=company.id, active=True, notes=_now())
            session.add(watchlist)
            await session.commit()
            await session.refresh(company)
            return _company_to_dict(company, watchlist)

    async def remove_company(self, company_id: str) -> bool:
        await self._ensure_initialized()
        if not company_id.startswith("cmp-"):
            return False
        try:
            db_id = int(company_id[4:])
        except ValueError:
            return False
        async with SessionLocal() as session:
            result = await session.execute(select(WatchlistItem).where(WatchlistItem.company_id == db_id))
            item = result.scalar_one_or_none()
            if not item:
                return False
            item.active = False
            await session.commit()
            return True

    async def list_contacts(self) -> list[dict[str, Any]]:
        await self._ensure_initialized()
        async with SessionLocal() as session:
            result = await session.execute(select(Contact))
            return [_contact_to_dict(c) for c in result.scalars().all()]

    async def add_contact(self, name: str, email: str, organization: str, *, role: str = "", department: str = "") -> dict[str, Any]:
        await self._ensure_initialized()
        async with SessionLocal() as session:
            contact = Contact(name=name, email=email.strip().lower(), allowlisted=True)
            session.add(contact)
            await session.commit()
            await session.refresh(contact)
            return _contact_to_dict(contact)

    async def remove_contact(self, contact_id: str) -> bool:
        await self._ensure_initialized()
        if not contact_id.startswith("ct-"):
            return False
        try:
            db_id = int(contact_id[3:])
        except ValueError:
            return False
        async with SessionLocal() as session:
            result = await session.execute(select(Contact).where(Contact.id == db_id))
            contact = result.scalar_one_or_none()
            if not contact:
                return False
            await session.delete(contact)
            await session.commit()
            return True

    async def allowlisted_emails(self) -> set[str]:
        await self._ensure_initialized()
        async with SessionLocal() as session:
            result = await session.execute(select(Contact.email).where(Contact.allowlisted == True))
            return {row[0].lower() for row in result.all()}

    async def contact_by_email(self, email: str) -> dict[str, Any] | None:
        await self._ensure_initialized()
        async with SessionLocal() as session:
            result = await session.execute(select(Contact).where(Contact.email == email.strip().lower()))
            contact = result.scalar_one_or_none()
            return _contact_to_dict(contact) if contact else None

    async def put_run(self, run: dict[str, Any]) -> None:
        await self._ensure_initialized()
        async with SessionLocal() as session:
            run_id_str = run["id"]
            # First try to find by run_id column
            existing = await session.execute(
                select(Run).where(Run.run_id == run_id_str)
            )
            existing = existing.scalar_one_or_none()
            if existing:
                existing.status = run.get("status", existing.status)
                existing.brief_text = run.get("brief_text", existing.brief_text)
                existing.watchlist_snapshot = {
                    "companies": run.get("companyDetails", []),
                    "analysis_type": run.get("analysisType"),
                    "analysis_title": run.get("analysisTitle"),
                    "comparison_period": run.get("comparisonPeriod"),
                }
                existing.timeline = run.get("timeline", existing.timeline)
                existing.model_resolved = run.get("model_resolved", existing.model_resolved)
                existing.mode = run.get("mode", existing.mode)
                existing.error = run.get("error", existing.error)
                existing.updated_at = datetime.now(UTC)
                await session.commit()
                return

            company_details = run.get("companyDetails", [])
            watchlist_snapshot = {"companies": company_details}
            plan = {
                "analysis_type": run.get("analysisType"),
                "analysis_title": run.get("analysisTitle"),
                "comparison_period": run.get("comparisonPeriod"),
            }
            db_run = Run(
                run_id=run_id_str,
                status=run.get("status", "queued"),
                watchlist_snapshot=watchlist_snapshot,
                brief_text=run.get("brief_text"),
                plan=plan,
                timeline=run.get("timeline", []),
                mode=run.get("mode"),
                model_resolved=run.get("model_resolved"),
                error=run.get("error"),
            )
            session.add(db_run)
            await session.flush()

            for event in run.get("events", []):
                session.add(Event(
                    run_id=db_run.id,
                    event_type=event.get("type", ""),
                    payload=event.get("payload", {}),
                ))
            await session.commit()
            # Ensure the run is fully persisted with its ID
            await session.refresh(db_run)

    async def get_run(self, run_id: str) -> dict[str, Any] | None:
        await self._ensure_initialized()
        if not run_id.startswith("run-"):
            return None
        async with SessionLocal() as session:
            result = await session.execute(
                select(Run).where(Run.run_id == run_id)
            )
            run = result.scalar_one_or_none()
            if not run:
                return None
            events_result = await session.execute(
                select(Event).where(Event.run_id == run.id).order_by(Event.created_at)
            )
            events = events_result.scalars().all()
            return _run_to_dict(run, events)

    async def list_runs(self) -> list[dict[str, Any]]:
        await self._ensure_initialized()
        async with SessionLocal() as session:
            result = await session.execute(
                select(Run).order_by(Run.created_at.desc())
            )
            runs = result.scalars().all()
            output = []
            for run in runs:
                events_result = await session.execute(
                    select(Event).where(Event.run_id == run.id).order_by(Event.created_at)
                )
                events = events_result.scalars().all()
                output.append(_run_to_dict(run, events))
            return output

    async def update_run(self, run_id: str, **fields: Any) -> dict[str, Any] | None:
        await self._ensure_initialized()
        if not run_id.startswith("run-"):
            return None
        async with SessionLocal() as session:
            result = await session.execute(
                select(Run).where(Run.run_id == run_id)
            )
            run = result.scalar_one_or_none()
            if not run:
                return None
            if "status" in fields:
                run.status = fields["status"]
            if "brief_text" in fields:
                run.brief_text = fields["brief_text"]
            if "model_resolved" in fields:
                run.model_resolved = fields["model_resolved"]
            if "mode" in fields:
                run.mode = fields["mode"]
            if "error" in fields:
                run.error = fields["error"]
            if "conflicts" in fields:
                run.conflicts = fields["conflicts"]
            if "approvedAt" in fields:
                # Store in watchlist_snapshot or separate column if needed
                pass
            run.updated_at = datetime.now(UTC)
            await session.commit()
            events_result = await session.execute(
                select(Event).where(Event.run_id == run.id).order_by(Event.created_at)
            )
            events = events_result.scalars().all()
            return _run_to_dict(run, events)

    async def put_briefing(self, run_id: str, briefing: dict[str, Any]) -> None:
        await self._ensure_initialized()
        if not run_id.startswith("run-"):
            return
        async with SessionLocal() as session:
            result = await session.execute(
                select(Run).where(Run.run_id == run_id)
            )
            run = result.scalar_one_or_none()
            if not run:
                return
            db_id = run.id
            await session.execute(delete(BriefingClaim).where(BriefingClaim.run_id == db_id))
            for idx, claim in enumerate(briefing.get("claims", [])):
                session.add(BriefingClaim(
                    run_id=db_id,
                    text=claim.get("text", ""),
                    citations=claim.get("citations", []),
                    numeric_state=claim.get("badges", [{}])[0].get("state", "unverified") if claim.get("badges") else "unverified",
                    critic_status="pending",
                ))
            await session.commit()

    async def get_briefing(self, run_id: str) -> dict[str, Any] | None:
        await self._ensure_initialized()
        if not run_id.startswith("run-"):
            return None
        async with SessionLocal() as session:
            result = await session.execute(
                select(Run).where(Run.run_id == run_id)
            )
            run = result.scalar_one_or_none()
            if not run:
                return None
            db_id = run.id
            claims_result = await session.execute(
                select(BriefingClaim).where(BriefingClaim.run_id == db_id)
            )
            claims = claims_result.scalars().all()
            return {
                "runId": run_id,
                "title": run.brief_text or "Briefing",
                "generatedAt": _now(),
                "executiveSummary": "",
                "claims": [
                    {
                        "id": f"clm-{c.id}",
                        "company": run.brief_text or "",
                        "severity": "medium",
                        "text": c.text,
                        "badges": [{"state": c.numeric_state, "count": 1}],
                        "citations": c.citations,
                    }
                    for c in claims
                ],
            }

    async def put_approval(self, approval: dict[str, Any]) -> None:
        await self._ensure_initialized()
        async with SessionLocal() as session:
            approval_id_str = approval["id"]
            if approval_id_str.startswith("apr-"):
                try:
                    db_id = int(approval_id_str[4:])
                    existing = await session.get(Action, db_id)
                    if existing:
                        existing.status = approval.get("status", existing.status)
                        existing.payload = approval.get("payload", existing.payload)
                        existing.rendered_bytes = approval.get("renderedActionBytes", existing.rendered_bytes)
                        existing.policy_decision = approval.get("policy_decision", existing.policy_decision)
                        if approval.get("status") in {"approved", "sent"}:
                            existing.executed_at = datetime.now(UTC)
                        await session.commit()
                        return
                except ValueError:
                    pass

            # Look up run by run_id string to get the database integer ID
            run_id_str = approval.get("runId", "")
            run_db_id = None
            if run_id_str.startswith("run-"):
                result = await session.execute(
                    select(Run).where(Run.run_id == run_id_str)
                )
                run = result.scalar_one_or_none()
                if run:
                    run_db_id = run.id

            action = Action(
                run_id=run_db_id or 0,
                action_type=approval.get("action_type", "report"),
                payload={**approval.get("payload", {}), "_run_id_str": approval.get("runId", "")},
                rendered_bytes=approval.get("renderedActionBytes", ""),
                status=approval.get("status", "pending"),
                idempotency_key=approval.get("idempotency_key", f"idem-{uuid4().hex[:12]}"),
                policy_decision=approval.get("policy_decision"),
                approver=approval.get("approver"),
            )
            session.add(action)
            await session.commit()

    async def list_approvals(self, pending_only: bool = True) -> list[dict[str, Any]]:
        await self._ensure_initialized()
        async with SessionLocal() as session:
            query = select(Action).where(Action.action_type == "report")
            if pending_only:
                query = query.where(Action.status == "pending")
            query = query.order_by(Action.created_at.desc())
            result = await session.execute(query)
            return [_approval_to_dict(a) for a in result.scalars().all()]

    async def get_approval(self, approval_id: str) -> dict[str, Any] | None:
        await self._ensure_initialized()
        if not approval_id.startswith("apr-"):
            return None
        try:
            db_id = int(approval_id[4:])
        except ValueError:
            return None
        async with SessionLocal() as session:
            action = await session.get(Action, db_id)
            return _approval_to_dict(action) if action else None

    async def update_approval(self, approval_id: str, **fields: Any) -> dict[str, Any] | None:
        await self._ensure_initialized()
        if not approval_id.startswith("apr-"):
            return None
        try:
            db_id = int(approval_id[4:])
        except ValueError:
            return None
        async with SessionLocal() as session:
            action = await session.get(Action, db_id)
            if not action:
                return None
            if "status" in fields:
                action.status = fields["status"]
                if fields["status"] in {"approved", "sent"}:
                    action.executed_at = datetime.now(UTC)
            if "payload" in fields:
                action.payload = fields["payload"]
            if "renderedActionBytes" in fields:
                action.rendered_bytes = fields["renderedActionBytes"]
            if "policy_decision" in fields:
                action.policy_decision = fields["policy_decision"]
            if "approval_audit" in fields:
                # Store audit trail in payload for now (no migration needed)
                if action.payload is None:
                    action.payload = {}
                action.payload["_approval_audit"] = fields["approval_audit"]
            await session.commit()
            return _approval_to_dict(action)

    async def add_action(self, action: dict[str, Any]) -> None:
        await self._ensure_initialized()
        async with SessionLocal() as session:
            run_id_str = action.get("runId", "")
            run_db_id = None
            if run_id_str.startswith("run-"):
                result = await session.execute(
                    select(Run).where(Run.run_id == run_id_str)
                )
                run = result.scalar_one_or_none()
                if run:
                    run_db_id = run.id

            db_action = Action(
                run_id=run_db_id or 0,
                action_type=action.get("actionType", action.get("action", "unknown")),
                payload=action,
                rendered_bytes=action.get("renderedActionBytes", ""),
                status=action.get("status", "prepared"),
                idempotency_key=action.get("idempotency_key", f"act-{uuid4().hex[:12]}"),
                policy_decision=action.get("reason"),
                approver=action.get("actor"),
            )
            session.add(db_action)
            await session.commit()
            await session.refresh(db_action)
            return _action_to_dict(db_action)

    async def add_activity(self, action: dict[str, Any]) -> dict[str, Any] | None:
        return await self.add_action(action)

    async def list_actions(self) -> list[dict[str, Any]]:
        await self._ensure_initialized()
        async with SessionLocal() as session:
            result = await session.execute(select(Action).order_by(Action.created_at.desc()))
            return [_action_to_dict(a) for a in result.scalars().all()]

    async def dashboard(self) -> dict[str, Any]:
        await self._ensure_initialized()
        async with SessionLocal() as session:
            companies_count = await session.execute(select(func.count(Company.id)).join(WatchlistItem).where(WatchlistItem.active == True))
            watchlist_count = companies_count.scalar() or 0

            runs_result = await session.execute(select(Run))
            runs = runs_result.scalars().all()

            pending_approvals = await session.execute(
                select(func.count(Action.id)).where(Action.action_type == "report").where(Action.status == "pending")
            )
            pending = pending_approvals.scalar() or 0

            active = sum(1 for r in runs if r.status in {"queued", "running"})
            live_runs = [r for r in runs if r.mode == "live"]
            sample_runs = [r for r in runs if r.mode != "live"]

            verified_live = 0
            verified_sample = 0
            for run in runs:
                is_sample = run.mode != "live"
                claims_result = await session.execute(
                    select(BriefingClaim).where(BriefingClaim.run_id == run.id)
                )
                for claim in claims_result.scalars().all():
                    if claim.numeric_state in {"xbrl_verified", "inline_xbrl_verified", "source_supported"}:
                        if is_sample:
                            verified_sample += 1
                        else:
                            verified_live += 1

            recent_runs = sorted(runs, key=lambda r: r.created_at, reverse=True)[:5]
            summaries = []
            for r in recent_runs:
                companies = (r.watchlist_snapshot or {}).get("companies", [])
                summaries.append({
                    "id": r.run_id,
                    "name": r.brief_text or "Unnamed run",
                    "status": r.status,
                    "startedAt": r.created_at.isoformat().replace("+00:00", "Z"),
                    "completedAt": r.updated_at.isoformat().replace("+00:00", "Z") if r.updated_at else None,
                    "companies": [c.get("ticker", "") for c in companies],
                    "filings": 0,
                    "federalRegisterItems": 0,
"conflicts": run.conflicts,
                    "sample": r.mode != "live",
                    "dataSource": "live" if r.mode == "live" else "sample",
                    "analysisType": (r.plan or {}).get("analysis_type"),
                    "analysisTitle": (r.plan or {}).get("analysis_title"),
                })

            return {
                "watchlistCount": watchlist_count,
                "activeRuns": active,
                "pendingApprovals": pending,
                "verifiedClaims": verified_live + verified_sample,
                "verifiedClaimsLive": verified_live,
                "verifiedClaimsSample": verified_sample,
                "sourcesProcessed": 0,
                "sourcesProcessedLive": 0,
                "sourcesProcessedSample": 0,
                "liveRuns": len(live_runs),
                "sampleRuns": len(sample_runs),
                "costUsdTotal": 0,
                "lastRunId": recent_runs[0].run_id if recent_runs else None,
                "lastRunStatus": recent_runs[0].status if recent_runs else None,
                "recentRuns": summaries,
            }


store = DbStore()