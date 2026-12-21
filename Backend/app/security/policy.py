from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from app.tools.hashing import stable_hash

class PolicyDecision(StrEnum):
    allow = "Allow"
    deny = "Deny"
    require_approval = "RequireApproval"

@dataclass(frozen=True)
class PolicyResult:
    decision: PolicyDecision
    reason: str
    audit: dict[str, Any] | None = None

class PolicyEngine:
    POLICY_VERSION = "1.0.0"
    
    def decide_action(
        self, 
        action_type: str, 
        payload: dict[str, Any], 
        *, 
        demo_mode: bool = False,
        actor: str | None = None,
        evidence_snapshot: dict[str, Any] | None = None
    ) -> PolicyResult:
        if action_type not in {"email", "sheet", "report"}:
            return PolicyResult(PolicyDecision.deny, "unknown action type")
        if payload.get("tainted"):
            return PolicyResult(PolicyDecision.deny, "tainted payload cannot execute")
        if action_type == "email" and not payload.get("to"):
            return PolicyResult(PolicyDecision.deny, "email action requires recipients")
        
        evidence_hash = stable_hash(evidence_snapshot) if evidence_snapshot else None
        
        if demo_mode:
            audit = {
                "actor": actor or "demo_mode",
                "policyVersion": self.POLICY_VERSION,
                "evidenceSnapshotHash": evidence_hash,
                "timestamp": datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
                "autoApproved": True,
                "mode": "demo",
            }
            return PolicyResult(PolicyDecision.allow, "demo mode auto approval", audit=audit)
        
        audit = {
            "actor": actor or "system",
            "policyVersion": self.POLICY_VERSION,
            "evidenceSnapshotHash": evidence_hash,
            "timestamp": datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
            "autoApproved": False,
            "mode": "live",
        }
        return PolicyResult(PolicyDecision.require_approval, "human approval required", audit=audit)
