with open('app/workflow/orchestrator.py', 'r') as f:
    content = f.read()

# Add the missing methods before the orchestrator instance
new_methods = '''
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
'''

if content.endswith('orchestrator = Orchestrator()\n'):
    content = content.replace('orchestrator = Orchestrator()\n', new_methods)
else:
    content = content.rstrip() + '\n\n' + new_methods

with open('app/workflow/orchestrator.py', 'w') as f:
    f.write(content)

print('Added missing methods')