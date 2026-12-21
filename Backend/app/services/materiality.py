"""Transparent materiality / priority rules (no arbitrary LLM severity)."""

from __future__ import annotations

from typing import Any


def assign_priority(
    *,
    text: str,
    analyst_id: str | None = None,
    has_verified_number: bool = False,
    is_risk_delta: bool = False,
    is_8k_event: bool = False,
    fr_hit: bool = False,
) -> dict[str, Any]:
    lowered = (text or "").lower()
    score = 0
    reasons: list[str] = []

    if is_8k_event:
        score += 3
        reasons.append("Current-report (8-K) event")
    if is_risk_delta:
        score += 2
        reasons.append("Risk-factor language changed versus prior period")
    if has_verified_number:
        score += 2
        reasons.append("Includes a verified financial fact")
    if fr_hit:
        score += 2
        reasons.append("Linked to a Federal Register notice")
    if any(tok in lowered for tok in ("going concern", "default", "restatement", "material weakness")):
        score += 3
        reasons.append("Contains high-impact disclosure language")
    if any(tok in lowered for tok in ("impairment", "litigation", "investigation", "cyber")):
        score += 1
        reasons.append("Mentions elevated operational or legal risk")
    if analyst_id == "numbers" and has_verified_number:
        score += 1
        reasons.append("Numeric analyst finding with tagged support")

    if score >= 5:
        priority = "high"
    elif score >= 2:
        priority = "medium"
    else:
        priority = "low"

    if not reasons:
        reasons.append("Default priority from limited corroborating signals")

    return {
        "priority": priority,
        "score": score,
        "rationale": "; ".join(reasons),
        "inference": False,
    }
