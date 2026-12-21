"""Strict runtime report contract. Models write this JSON; the PDF renderer owns design."""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.schemas.analysis_tasks import AnalysisType

FactKind = Literal["fact", "inference"]
Confidence = Literal["high", "medium", "low"]
FindingStatus = Literal["verified", "unverified", "conflicting"]
AnalysisKind = Literal["live", "sample"]
SourceRole = Literal["current", "comparable", "contextual", "federal_register", "other"]


class ReportMeta(BaseModel):
    company_name: str
    ticker: str
    cik: str
    analysis_type: AnalysisType
    analysis_title: str
    comparison_mode: str
    generated_at: str
    analysis_kind: AnalysisKind = "live"
    audience_roles: list[str] = Field(default_factory=list)


class KpiComparison(BaseModel):
    metric: str
    unit: str = ""
    current_display: str
    prior_display: str = "—"
    current_period_label: str = ""
    prior_period_label: str = ""
    delta_display: str = "—"
    pct_change_display: str = "—"
    comparable: bool = False
    current_accession: str | None = None
    prior_accession: str | None = None
    current_form: str | None = None
    prior_form: str | None = None
    source_ids: list[str] = Field(default_factory=list)
    duration_bucket: str | None = None
    current_fp: str | None = None
    prior_fp: str | None = None
    current_duration_days: int | None = None
    prior_duration_days: int | None = None


class FindingBlock(BaseModel):
    title: str
    body: str
    why_it_matters: str = ""
    fact_or_inference: FactKind = "fact"
    confidence: Confidence = "medium"
    source_ids: list[str] = Field(default_factory=list)
    status: FindingStatus = "verified"
    category: str | None = None
    severity: Literal["low", "medium", "high"] = "medium"
    excerpt: str = ""

    @field_validator("title", "body", "why_it_matters", "excerpt")
    @classmethod
    def _no_layout_markup(cls, value: str) -> str:
        text = value or ""
        lowered = text.lower()
        if "```" in text or "<html" in lowered or "<style" in lowered:
            raise ValueError("layout markup is not allowed in report fields")
        if "---" in text and "+++" in text:
            raise ValueError("raw diff syntax is not allowed")
        if "@@" in text:
            raise ValueError("raw diff syntax is not allowed")
        return text


class SourceAppendixItem(BaseModel):
    source_id: str
    form: str = ""
    filing_date: str = ""
    accession: str | None = None
    url: str = ""
    role: SourceRole = "other"
    label: str = ""
    cik: str | None = None


class ReportDocument(BaseModel):
    meta: ReportMeta
    executive_summary: str
    kpi_comparisons: list[KpiComparison] = Field(default_factory=list)
    findings: list[FindingBlock] = Field(default_factory=list)
    analyst_actions: list[str] = Field(default_factory=list)
    recommended_audience_roles: list[str] = Field(default_factory=list)
    sources: list[SourceAppendixItem] = Field(default_factory=list)
    coverage_notes: list[str] = Field(default_factory=list)
    page_outline: list[str] = Field(default_factory=list)

    @field_validator("executive_summary")
    @classmethod
    def _summary_clean(cls, value: str) -> str:
        text = (value or "").strip()
        if not text:
            raise ValueError("executive_summary is required")
        if "```" in text or ("---" in text and "+++" in text) or "@@" in text:
            raise ValueError("executive_summary contains forbidden markup")
        return text

    def allowed_source_ids(self) -> set[str]:
        return {item.source_id for item in self.sources if item.source_id}

    def model_dump_customer(self) -> dict[str, Any]:
        """Return a sanitized copy safe for customer-facing PDF and UI."""
        data = self.model_dump()
        _ROLE_FRIENDLY = {
            "FP&A": "Corporate Finance",
            "CFO": "Chief Financial Officer",
            "IR": "Equity Analyst",
            "Legal": "Legal Counsel",
            "Compliance": "Risk & Compliance",
        }
        data["recommended_audience_roles"] = [
            _ROLE_FRIENDLY.get(r, r) for r in data.get("recommended_audience_roles") or []
        ]
        if data.get("meta") and data["meta"].get("audience_roles"):
            data["meta"]["audience_roles"] = [
                _ROLE_FRIENDLY.get(r, r) for r in data["meta"]["audience_roles"]
            ]
        _INTERNAL_RE = re.compile(
            r"(allowed_source_ids|filing-[a-z0-9\-]+|kpi-prior-[a-z0-9\-]+|kpi-cur-[a-z0-9\-]+|"
            r"seed-[a-z0-9\-]+|return_schema|no_pdf_html_css_markdown|"
            r"numbers_are_read_only|cite_only_allowed_source_ids|task_must_stay_scoped)",
            re.I,
        )
        for src in data.get("sources") or []:
            sid = src.get("source_id") or ""
            if _INTERNAL_RE.match(sid):
                src["source_id"] = src.get("label") or src.get("form") or sid
            src.pop("cik", None)
            role = src.get("role") or "other"
            src["role_display"] = {
                "current": "Current filing",
                "comparable": "Prior comparable",
                "contextual": "Reference material",
                "federal_register": "Federal Register",
            }.get(role, role.replace("_", " ").title())
        for finding in data.get("findings") or []:
            finding["source_ids"] = [
                sid for sid in finding.get("source_ids", [])
                if not _INTERNAL_RE.match(sid)
            ] or finding.get("source_ids", [])
        data.pop("page_outline", None)
        return data
