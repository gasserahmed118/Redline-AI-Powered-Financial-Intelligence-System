"""Customer-facing analysis tasks for public-company SEC intelligence."""

from __future__ import annotations

from typing import Any, Literal

AnalysisType = Literal[
    "earnings_kpi",
    "risk_factor_changes",
    "material_events",
    "regulatory_watch",
    "executive_brief",
]

ANALYSIS_TASKS: dict[str, dict[str, Any]] = {
    "earnings_kpi": {
        "id": "earnings_kpi",
        "title": "Earnings & KPI Review",
        "summary": "Compare current and prior period revenue, income, EPS, cash, and margins using tagged financial facts.",
        "forms": ["10-K", "10-Q"],
        "sections": ["7", "8", "2"],
        "needs_xbrl": True,
        "needs_fr": False,
        "comparison_default": "prior_comparable",
        "unsupported_security_types": ["warrant", "unit", "right", "etf"],
    },
    "risk_factor_changes": {
        "id": "risk_factor_changes",
        "title": "Risk Factor Changes",
        "summary": "Identify added, removed, and materially rewritten risk language with direct filing excerpts.",
        "forms": ["10-K", "10-Q"],
        "sections": ["1A"],
        "needs_xbrl": False,
        "needs_fr": False,
        "comparison_default": "prior_comparable",
        "unsupported_security_types": ["warrant", "unit", "right", "etf"],
    },
    "material_events": {
        "id": "material_events",
        "title": "Material Events Monitor",
        "summary": "Review recent 8-K item disclosures, dates, and why each event may matter.",
        "forms": ["8-K"],
        "sections": ["1.01", "2.01", "2.02", "5.02", "7.01", "8.01"],
        "needs_xbrl": False,
        "needs_fr": False,
        "comparison_default": "lookback",
        "unsupported_security_types": ["warrant", "unit", "right", "etf"],
    },
    "regulatory_watch": {
        "id": "regulatory_watch",
        "title": "Regulatory Watch",
        "summary": "Map Federal Register notices to company exposure, or report an honest zero-result coverage state.",
        "forms": ["10-K", "10-Q", "8-K"],
        "sections": ["1A", "7"],
        "needs_xbrl": False,
        "needs_fr": True,
        "comparison_default": "lookback",
        "unsupported_security_types": [],
    },
    "executive_brief": {
        "id": "executive_brief",
        "title": "Executive Filing Brief",
        "summary": "Produce a concise cross-filing brief with verified facts, material changes, and analyst follow-ups.",
        "forms": ["10-K", "10-Q", "8-K"],
        "sections": ["1A", "2", "7", "7A", "8"],
        "needs_xbrl": True,
        "needs_fr": True,
        "comparison_default": "prior_period",
        "unsupported_security_types": ["warrant", "unit", "right", "etf"],
    },
}

DEFAULT_ANALYSIS_TYPE: AnalysisType = "executive_brief"


def normalize_analysis_type(value: str | None) -> AnalysisType:
    if value and value in ANALYSIS_TASKS:
        return value  # type: ignore[return-value]
    return DEFAULT_ANALYSIS_TYPE


def task_card(analysis_type: AnalysisType | str) -> dict[str, Any]:
    key = normalize_analysis_type(analysis_type)
    return dict(ANALYSIS_TASKS[key])


def all_task_cards() -> list[dict[str, Any]]:
    return [dict(task) for task in ANALYSIS_TASKS.values()]
