"""Thematic helpers for Item 1A risk-factor change completeness."""

from __future__ import annotations

import re
from typing import Any

RISK_THEMES: list[tuple[str, tuple[str, ...]]] = [
    (
        "component_constraints_costs",
        (
            "component",
            "supplier",
            "suppliers",
            "shortage",
            "shortages",
            "increasing cost",
            "increasing costs",
            "price fluctuation",
            "price fluctuations",
            "semiconductor",
        ),
    ),
    (
        "trend_intensification",
        (
            "intensify",
            "intensifying",
            "expected to continue",
            "continue to",
            "increasingly",
            "trend",
        ),
    ),
    (
        "ai_ml_computing",
        (
            "artificial intelligence",
            "machine learning",
            "ai/ml",
            "ai and ml",
            "computing resource",
            "computing resources",
            "high-performance computing",
            "compute",
        ),
    ),
    (
        "cloud_capacity",
        (
            "cloud",
            "third-party cloud",
            "cloud capacity",
            "data center",
            "hosting",
        ),
    ),
    (
        "lead_times",
        (
            "lead time",
            "lead times",
            "longer lead",
            "extended lead",
        ),
    ),
    (
        "business_impact",
        (
            "operating result",
            "operating results",
            "financial condition",
            "business",
            "adversely affect",
            "materially",
            "commercially reasonable",
        ),
    ),
]

INCORP_BY_REF_RE = re.compile(
    r"incorporat(?:ed|es|ing)\s+by\s+reference|"
    r"Item\s+1A\s+of\s+the\s+(?:second|first|third|fourth)?\s*quarter|"
    r"no\s+material\s+changes?\s+to\s+(?:the\s+)?(?:Company'?s\s+)?risk\s+factors",
    re.I,
)


def detect_incorporation_boilerplate(text: str) -> bool:
    """True only for short Item 1A stubs that mainly incorporate by reference.

    Long Item 1A sections often open with incorporation / 'no material changes'
    language and then disclose substantive updates — those must NOT be treated
    as boilerplate-only.
    """
    body = (text or "").strip()
    if not body:
        return True
    if len(body) >= 2000:
        return False
    return bool(INCORP_BY_REF_RE.search(body))


def theme_hits(text: str) -> list[str]:
    lowered = (text or "").lower()
    hits: list[str] = []
    for theme_id, keywords in RISK_THEMES:
        if any(kw in lowered for kw in keywords):
            hits.append(theme_id)
    return hits


def theme_coverage_note(excerpt: str, *, required: list[str] | None = None) -> str | None:
    """Return an honest partial-coverage note when expected themes are missing."""
    required = required or [t[0] for t in RISK_THEMES]
    present = set(theme_hits(excerpt))
    missing = [t for t in required if t not in present]
    if not missing:
        return None
    labels = {
        "component_constraints_costs": "component constraints/costs",
        "trend_intensification": "expected trend intensification",
        "ai_ml_computing": "AI/ML computing-resource demand",
        "cloud_capacity": "third-party cloud capacity",
        "lead_times": "lead times",
        "business_impact": "business impact",
    }
    missing_labels = [labels.get(m, m) for m in missing]
    return (
        "Risk comparison coverage is partial. Themes not clearly evidenced in retrieved "
        f"Item 1A excerpts: {', '.join(missing_labels)}. "
        "This report should not be read as a complete risk-factor comparison."
    )


def thematic_excerpt(text: str, *, max_chars: int = 2200) -> str:
    """Build a multi-sentence excerpt covering known Item 1A risk themes."""
    body = text or ""
    if not body:
        return ""
    theme_keywords = [
        ("component", ("component", "supplier", "increasing cost", "price fluctuation", "shortage")),
        ("ai", ("artificial intelligence", "machine learning", "ai/ml", "computing resource")),
        ("cloud", ("cloud computing", "third-party cloud", "cloud capacity")),
        ("lead", ("lead time", "lead times", "extended lead")),
        ("intensify", ("intensify", "intensifying", "expected to continue", "expects these trends")),
        ("impact", ("operating result", "financial condition", "materially adversely", "gross margin")),
    ]
    sentences = re.split(r"(?<=[.!?])\s+", body)
    picked: list[str] = []
    seen: set[str] = set()
    for _theme, keywords in theme_keywords:
        for sent in sentences:
            low = sent.lower()
            if any(kw in low for kw in keywords):
                key = sent.strip()
                if key and key not in seen:
                    seen.add(key)
                    picked.append(key)
                break
    if not picked:
        return body[:max_chars]
    return " ".join(picked)[:max_chars]


def enrich_risk_delta(delta: dict[str, Any]) -> dict[str, Any]:
    excerpt = str(delta.get("excerpt") or "")
    themes = theme_hits(excerpt)
    out = dict(delta)
    out["themes"] = themes
    out["themeLabels"] = [
        {
            "component_constraints_costs": "Component constraints/costs",
            "trend_intensification": "Trend intensification",
            "ai_ml_computing": "AI/ML computing resources",
            "cloud_capacity": "Cloud capacity",
            "lead_times": "Lead times",
            "business_impact": "Business impact",
        }.get(t, t)
        for t in themes
    ]
    return out
