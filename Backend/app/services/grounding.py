"""Claim grounding against known evidence IDs."""

from __future__ import annotations

import re
from typing import Any

EVIDENCE_REF_RE = re.compile(r"\[evidence:([a-zA-Z0-9\-]+)\]")


def _tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", text.lower()) if len(t) > 2}


def supports_claim(claim: str, evidence: str, threshold: float = 0.55) -> dict[str, Any]:
    if not claim.strip() or not evidence.strip():
        return {"supported": False, "score": 0.0, "reason": "empty claim or evidence"}
    if claim.lower() in evidence.lower():
        return {"supported": True, "score": 1.0, "reason": "claim contained in evidence"}
    ct = _tokens(claim)
    et = _tokens(evidence)
    score = len(ct & et) / max(1, len(ct))
    return {"supported": score >= threshold, "score": score, "reason": "token overlap heuristic"}


def extract_evidence_ids(text: str) -> list[str]:
    return EVIDENCE_REF_RE.findall(text or "")


def ground_claim(
    claim_text: str,
    evidence_map: dict[str, Any],
    *,
    claimed_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Accept only evidence IDs that exist; reject hallucinated citations."""
    ids = claimed_ids or extract_evidence_ids(claim_text)
    known = []
    unknown = []
    for evidence_id in ids:
        if evidence_id in evidence_map:
            known.append(evidence_id)
        else:
            unknown.append(evidence_id)

    if unknown and not known:
        return {
            "accepted": False,
            "state": "unverified",
            "reason": "hallucinated_evidence_ids",
            "unknownIds": unknown,
            "evidenceIds": [],
        }

    # If no explicit IDs, try token support against all excerpts
    if not known:
        best = None
        for evidence_id, item in evidence_map.items():
            excerpt = item.excerpt if hasattr(item, "excerpt") else (item.get("excerpt") if isinstance(item, dict) else "")
            result = supports_claim(claim_text, excerpt or "")
            if result["supported"] and (best is None or result["score"] > best["score"]):
                best = {"evidenceId": evidence_id, **result}
        if best:
            return {
                "accepted": True,
                "state": "source_supported",
                "reason": best["reason"],
                "evidenceIds": [best["evidenceId"]],
                "unknownIds": [],
            }
        return {
            "accepted": False,
            "state": "unverified",
            "reason": "no_supporting_evidence",
            "evidenceIds": [],
            "unknownIds": [],
        }

    # Validate overlap against known evidence
    supported_ids = []
    for evidence_id in known:
        item = evidence_map[evidence_id]
        excerpt = item.excerpt if hasattr(item, "excerpt") else item.get("excerpt", "")
        if supports_claim(claim_text, excerpt or "")["supported"]:
            supported_ids.append(evidence_id)
    if not supported_ids:
        return {
            "accepted": False,
            "state": "unverified",
            "reason": "evidence_ids_not_supporting_claim",
            "evidenceIds": known,
            "unknownIds": unknown,
        }
    return {
        "accepted": True,
        "state": "source_supported",
        "reason": "grounded",
        "evidenceIds": supported_ids,
        "unknownIds": unknown,
    }
