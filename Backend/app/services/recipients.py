"""Deterministic, explainable recipient recommendations. Never auto-select or send."""

from __future__ import annotations

from typing import Any

from app.schemas.analysis_tasks import normalize_analysis_type

TASK_ROLES: dict[str, list[str]] = {
    "earnings_kpi": ["FP&A", "CFO", "IR"],
    "risk_factor_changes": ["Legal", "Compliance"],
    "material_events": ["CFO", "Legal", "IR"],
    "regulatory_watch": ["Legal", "Compliance"],
    "executive_brief": ["CFO", "IR", "Legal", "FP&A"],
}

_ROLE_KEYWORDS: list[tuple[tuple[str, ...], str]] = [
    (("cfo", "chief financial"), "CFO"),
    (("fp&a", "fpa", "financial planning", "finance", "controller", "treasury"), "FP&A"),
    (("investor", "ir", "shareholder"), "IR"),
    (("legal", "counsel", "attorney", "general counsel"), "Legal"),
    (("compliance", "regulatory", "policy"), "Compliance"),
]


def infer_roles(contact: dict[str, Any]) -> list[str]:
    hay = " ".join(
        str(contact.get(k) or "")
        for k in ("role", "department", "organization", "name")
    ).lower()
    hits: list[str] = []
    for keys, role in _ROLE_KEYWORDS:
        if any(key in hay for key in keys) and role not in hits:
            hits.append(role)
    return hits


def recommend_recipients(
    *,
    analysis_type: str | None,
    contacts: list[dict[str, Any]],
    severity: str | None = None,
    verification_status: str | None = None,
    companies: list[str] | None = None,
) -> dict[str, Any]:
    task = normalize_analysis_type(analysis_type)
    roles = list(TASK_ROLES.get(task, ["IR"]))
    ranked: list[dict[str, Any]] = []
    for contact in contacts:
        contact_roles = infer_roles(contact)
        overlap = [r for r in roles if r in contact_roles]
        if not overlap:
            continue
        reasons = [
            f"this {task.replace('_', ' ')} report is intended for {', '.join(overlap)}",
            f"listed under {contact.get('organization') or contact.get('department') or contact.get('role') or 'the team'}",
        ]
        if severity in {"high", "critical"}:
            reasons.append("finding severity is material")
        if verification_status == "verified":
            reasons.append("verified evidence is ready for distribution after approval")
        if companies:
            reasons.append("covers " + ", ".join(companies))
        ranked.append(
            {
                "contactId": contact.get("id"),
                "name": contact.get("name"),
                "email": contact.get("email"),
                "organization": contact.get("organization"),
                "roles": overlap,
                "suggestedBecause": "Suggested because " + "; ".join(reasons) + ".",
                "selected": False,
            }
        )
    ranked.sort(key=lambda row: (0 if "CFO" in row["roles"] else 1, row.get("name") or ""))
    return {
        "recommendedRoles": roles,
        "matches": ranked,
        "autoSelected": False,
        "instruction": (
            "Select a team member to share with after you approve the report. "
            "Redline will not send anything automatically."
            if ranked
            else (
                f"No matching team member is on file for {', '.join(roles)}. "
                "Add or select a team member before sharing."
            )
        ),
    }
