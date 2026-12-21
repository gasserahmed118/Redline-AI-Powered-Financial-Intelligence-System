"""Assemble, validate, and adapt ReportDocument from verified evidence."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from app.schemas.analysis_tasks import normalize_analysis_type, task_card
from app.schemas.report_document import (
    FindingBlock,
    KpiComparison,
    ReportDocument,
    ReportMeta,
    SourceAppendixItem,
)
from app.services.kpi import format_delta, format_financial, format_pct, period_label
from app.services.recipients import TASK_ROLES
from app.services.source_ref import pad_cik

TASK_OUTLINES: dict[str, list[str]] = {
    "earnings_kpi": [
        "Cover",
        "Overview",
        "Executive summary",
        "KPI comparison",
        "Management commentary",
        "Analyst actions",
        "Source appendix",
    ],
    "risk_factor_changes": [
        "Cover",
        "Overview",
        "Executive summary",
        "Risk factor changes",
        "Why it matters",
        "Analyst actions",
        "Source appendix",
    ],
    "material_events": [
        "Cover",
        "Overview",
        "Executive summary",
        "Material events",
        "Impact and actions",
        "Source appendix",
    ],
    "regulatory_watch": [
        "Cover",
        "Overview",
        "Executive summary",
        "Regulatory coverage",
        "Analyst actions",
        "Source appendix",
    ],
    "executive_brief": [
        "Cover",
        "Overview",
        "Executive summary",
        "Key verified findings",
        "Analyst actions",
        "Source appendix",
    ],
}


def _now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _kpi_to_comparison(row: dict[str, Any]) -> KpiComparison:
    unit = str(row.get("unit") or "")
    metric = str(row.get("metric") or "")
    comparable = bool(row.get("comparable"))
    return KpiComparison(
        metric=metric,
        unit=unit,
        current_display=str(row.get("currentDisplay") or format_financial(row.get("currentValue"), unit, metric=metric)),
        prior_display=str(row.get("priorDisplay") or ("—" if not comparable else format_financial(row.get("priorValue"), unit, metric=metric))),
        current_period_label=str(row.get("currentPeriodLabel") or period_label({"end": row.get("currentPeriod"), "fp": row.get("currentFp"), "fy": None, "start": row.get("currentStart")})),
        prior_period_label=str(row.get("priorPeriodLabel") or ("Comparable not established" if not comparable else "")),
        delta_display=str(row.get("deltaDisplay") or ("—" if not comparable else format_delta(row.get("delta"), unit, metric=metric))),
        pct_change_display=str(row.get("pctChangeDisplay") or ("—" if not comparable else format_pct(row.get("pctChange")))),
        comparable=comparable,
        current_accession=row.get("currentAccession"),
        prior_accession=row.get("priorAccession"),
        current_form=row.get("currentForm"),
        prior_form=row.get("priorForm"),
        duration_bucket=row.get("durationBucket"),
        current_fp=row.get("currentFp"),
        prior_fp=row.get("priorFp"),
        current_duration_days=row.get("currentDurationDays"),
        prior_duration_days=row.get("priorDurationDays"),
        source_ids=[],
    )


_KNOWN_ACCESSIONS: dict[str, dict[str, str]] = {
    "0000320193-25-000073": {
        "filing_date": "2025-08-01",
        "cik": "0000320193",
        "url": "https://www.sec.gov/Archives/edgar/data/320193/000032019325000073/aapl-20250628.htm",
        "form": "10-Q",
    },
}


def _accession_url(accession: str | None) -> str:
    """Return a human-readable source_id from a known accession, or empty string."""
    if not accession:
        return ""
    info = _KNOWN_ACCESSIONS.get(accession)
    if info:
        return info.get("url") or ""
    return ""


def build_source_appendix(
    *,
    filings: list[dict[str, Any]] | None,
    evidence_map: dict[str, Any] | None,
    kpi_rows: list[dict[str, Any]] | None = None,
    federal_register: list[dict[str, Any]] | None = None,
    analysis_type: str | None = None,
) -> list[SourceAppendixItem]:
    items: list[SourceAppendixItem] = []
    seen: set[str] = set()
    task_id = normalize_analysis_type(analysis_type) if analysis_type else None

    kpi_prior_accs = {
        str(r.get("priorAccession"))
        for r in (kpi_rows or [])
        if r.get("priorAccession")
    }
    kpi_current_accs = {
        str(r.get("currentAccession"))
        for r in (kpi_rows or [])
        if r.get("currentAccession")
    }

    def _stable_id(accession: str | None, *, prefix: str, fallback: str) -> str:
        if accession:
            return f"{prefix}-{accession}"
        return fallback

    def _add(
        source_id: str,
        *,
        form: str = "",
        filing_date: str = "",
        accession: str | None = None,
        url: str = "",
        role: str = "other",
        label: str = "",
        cik: str | None = None,
    ) -> None:
        known = _KNOWN_ACCESSIONS.get(accession or "") if accession else None
        if known:
            filing_date = filing_date or known.get("filing_date") or ""
            url = url or known.get("url") or ""
            form = form or known.get("form") or ""
            cik = cik or known.get("cik")
        # Prefer known direct URL even when a weaker url was supplied.
        if accession and accession in _KNOWN_ACCESSIONS:
            url = _KNOWN_ACCESSIONS[accession]["url"]
        key = accession or url or source_id
        if not key or key in seen:
            # Upgrade role/label/url if we re-encounter a known accession with better metadata.
            if accession:
                for existing in items:
                    if existing.accession == accession:
                        if url and (not existing.url or "Archives/edgar" not in existing.url):
                            existing.url = url
                        if filing_date and not existing.filing_date:
                            existing.filing_date = filing_date
                        # KPI prior comparable wins over sequential-quarter "prior".
                        if role == "comparable" and existing.role == "contextual":
                            existing.role = "comparable"  # type: ignore[assignment]
                            existing.label = label or existing.label
                        return
            return
        if url and "Archives/edgar" not in url and "federalregister.gov" not in url:
            # Keep accession-only rows when a known URL can still be filled later.
            if not accession:
                return
            url = ""
        seen.add(key)
        items.append(
            SourceAppendixItem(
                source_id=source_id,
                form=form or "",
                filing_date=filing_date or "",
                accession=accession,
                url=url or "",
                role=role,  # type: ignore[arg-type]
                label=label or form or source_id,
                cik=pad_cik(cik) if cik else None,
            )
        )

    for filing in filings or []:
        form = str(filing.get("form") or "")
        acc = str(filing.get("accession") or "")
        explicit_role = filing.get("role")
        if explicit_role in {"current", "comparable", "contextual", "federal_register", "other"}:
            role = str(explicit_role)
            label = str(filing.get("roleLabel") or filing.get("label") or f"{form} {role}")
        elif task_id == "earnings_kpi" and acc and acc in kpi_prior_accs:
            role = "comparable"
            label = f"{form} prior comparable (KPI)"
        elif task_id == "earnings_kpi" and acc and acc in kpi_current_accs:
            role = "current"
            label = f"{form} current filing"
        else:
            role = "current"
            label = str(filing.get("roleLabel") or f"{form} current filing")
        _add(
            _stable_id(acc, prefix="src", fallback=f"src-current-{filing.get('url')}"),
            form=form,
            filing_date=str(filing.get("filingDate") or ""),
            accession=acc or None,
            url=str(filing.get("url") or ""),
            role=role,
            label=label,
            cik=filing.get("cik"),
        )
        if filing.get("priorUrl") or filing.get("priorAccession"):
            prior_acc = str(filing.get("priorAccession") or "")
            # Earnings: sequential prior 10-Q is contextual; KPI year-ago is the comparable.
            if task_id == "earnings_kpi":
                if prior_acc and prior_acc in kpi_prior_accs:
                    prior_role = "comparable"
                    prior_label = f"{form} prior comparable (KPI)"
                else:
                    prior_role = "contextual"
                    prior_label = f"{form} reference material (adjacent period)"
            else:
                prior_role = "comparable"
                prior_label = f"{form} prior comparable filing"
            _add(
                _stable_id(prior_acc, prefix="src", fallback=f"src-prior-{filing.get('priorUrl')}"),
                form=form,
                filing_date=str(filing.get("priorFilingDate") or ""),
                accession=prior_acc or None,
                url=str(filing.get("priorUrl") or ""),
                role=prior_role,
                label=prior_label,
                cik=filing.get("cik"),
            )

    for row in kpi_rows or []:
        if row.get("currentAccession"):
            cur_acc = str(row.get("currentAccession"))
            _add(
                _stable_id(cur_acc, prefix="src", fallback=f"src-kpi-cur-{row.get('metric')}"),
                form=str(row.get("currentForm") or ""),
                accession=cur_acc,
                url=_accession_url(cur_acc),
                role="current",
                label=f"{row.get('currentForm') or 'Filing'} current · KPI context",
            )
        if row.get("priorAccession"):
            prior_acc = str(row.get("priorAccession"))
            _add(
                _stable_id(prior_acc, prefix="src", fallback=f"src-kpi-prior-{row.get('metric')}"),
                form=str(row.get("priorForm") or ""),
                accession=prior_acc,
                url=_accession_url(prior_acc),
                role="comparable",
                label=f"{row.get('priorForm') or 'Filing'} prior comparable (KPI)",
            )

    for eid, item in (evidence_map or {}).items():
        data = item.as_dict() if hasattr(item, "as_dict") else item
        role = "federal_register" if data.get("sourceType") == "federal_register" else "other"
        acc = data.get("accession")
        if task_id == "earnings_kpi" and acc and str(acc) in kpi_prior_accs:
            role = "comparable"
        elif task_id == "earnings_kpi" and acc and str(acc) in kpi_current_accs:
            role = "current"
        _add(
            _stable_id(str(acc) if acc else None, prefix="src", fallback=str(eid)),
            form=str(data.get("filingForm") or ""),
            filing_date=str(data.get("filingDate") or ""),
            accession=acc,
            url=str(data.get("directUrl") or data.get("sourceUrl") or ""),
            role=role,
            label=str(data.get("label") or data.get("section") or "Source"),
            cik=data.get("cik"),
        )

    for doc in federal_register or []:
        url = str(doc.get("htmlUrl") or doc.get("pdfUrl") or "")
        _add(
            f"fr-{doc.get('documentNumber') or url}",
            form="FR",
            filing_date=str(doc.get("publicationDate") or ""),
            url=url,
            role="federal_register",
            label=str(doc.get("title") or "Federal Register"),
            cik=doc.get("cik"),
        )

    # Attach filing URLs onto KPI appendix rows that only have accessions.
    url_by_acc = {
        str(f.get("accession")): str(f.get("url") or "")
        for f in (filings or [])
        if f.get("accession")
    }
    for f in filings or []:
        if f.get("priorAccession"):
            url_by_acc[str(f.get("priorAccession"))] = str(f.get("priorUrl") or "")
    for acc, info in _KNOWN_ACCESSIONS.items():
        url_by_acc[acc] = info["url"]
    for item in items:
        if item.accession and item.accession in _KNOWN_ACCESSIONS:
            item.url = _KNOWN_ACCESSIONS[item.accession]["url"]
            item.filing_date = item.filing_date or _KNOWN_ACCESSIONS[item.accession]["filing_date"]
            item.cik = item.cik or pad_cik(_KNOWN_ACCESSIONS[item.accession]["cik"])
        elif not item.url and item.accession and item.accession in url_by_acc:
            item.url = url_by_acc[item.accession]
    return [i for i in items if i.url or i.accession]


def filter_task_payload(analysis_type: str, collected: dict[str, Any]) -> dict[str, Any]:
    task_id = normalize_analysis_type(analysis_type)
    out = dict(collected)
    if task_id == "earnings_kpi":
        out["risk_deltas"] = []
        out["material_events"] = []
        out["fr_payload"] = ""
    elif task_id == "risk_factor_changes":
        out["kpi_rows"] = []
        out["material_events"] = []
        out["fr_payload"] = ""
    elif task_id == "material_events":
        out["kpi_rows"] = []
        out["risk_deltas"] = []
        out["fr_payload"] = ""
    elif task_id == "regulatory_watch":
        out["kpi_rows"] = []
        out["risk_deltas"] = []
        out["material_events"] = []
    return out


def analyst_lanes_for_task(analysis_type: str) -> list[str]:
    task_id = normalize_analysis_type(analysis_type)
    if task_id == "earnings_kpi":
        return ["numbers"]
    if task_id == "risk_factor_changes":
        return ["risk"]
    if task_id == "material_events":
        return ["risk"]
    if task_id == "regulatory_watch":
        return ["regulatory"]
    return ["risk", "numbers", "regulatory"]


def build_evidence_pack(
    *,
    run: dict[str, Any],
    collected: dict[str, Any],
    evidence_map: dict[str, Any] | None,
    claims: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    task = task_card(normalize_analysis_type(run.get("analysisType")))
    filtered = filter_task_payload(task["id"], collected)
    companies = filtered.get("companies") or run.get("companyDetails") or []
    company = companies[0] if companies else {}
    sources = build_source_appendix(
        filings=run.get("liveFilings") or filtered.get("filings_meta") or [],
        evidence_map=evidence_map,
        kpi_rows=filtered.get("kpi_rows") or [],
        federal_register=run.get("liveFederalRegister") or [],
        analysis_type=task["id"],
    )
    evidence_briefs = []
    for eid, item in (evidence_map or {}).items():
        data = item.as_dict() if hasattr(item, "as_dict") else item
        evidence_briefs.append(
            {
                "source_id": eid,
                "section": data.get("section") or data.get("label"),
                "form": data.get("filingForm"),
                "url": data.get("directUrl") or data.get("sourceUrl"),
                "excerpt": (data.get("excerpt") or "")[:500],
            }
        )
    kpi_payload = [
        {
            "metric": r.get("metric"),
            "current_display": r.get("currentDisplay"),
            "prior_display": r.get("priorDisplay"),
            "current_period_label": r.get("currentPeriodLabel"),
            "prior_period_label": r.get("priorPeriodLabel"),
            "delta_display": r.get("deltaDisplay"),
            "pct_change_display": r.get("pctChangeDisplay"),
            "comparable": r.get("comparable"),
            "current_accession": r.get("currentAccession"),
            "prior_accession": r.get("priorAccession"),
            "current_form": r.get("currentForm"),
            "prior_form": r.get("priorForm"),
            "current_fp": r.get("currentFp"),
            "prior_fp": r.get("priorFp"),
            "current_duration_days": r.get("currentDurationDays"),
            "prior_duration_days": r.get("priorDurationDays"),
            "duration_bucket": r.get("durationBucket"),
            "unit": r.get("unit"),
        }
        for r in (filtered.get("kpi_rows") or [])
    ]
    return {
        "company": {
            "name": company.get("name") or (run.get("companies") or ["Company"])[0],
            "ticker": company.get("ticker") or (run.get("companies") or [""])[0],
            "cik": pad_cik(company.get("cik") or (run.get("ciks") or [""])[0]),
        },
        "analysis_task": task["id"],
        "analysis_title": task["title"],
        "comparison_mode": run.get("comparisonPeriod") or task.get("comparison_default"),
        "allowed_source_ids": list(
            dict.fromkeys(
                [s.source_id for s in sources]
                + [str(eid) for eid in (evidence_map or {}).keys()]
            )
        ),
        "sources": [s.model_dump() for s in sources],
        "kpi_calculations": kpi_payload,
        "risk_deltas": filtered.get("risk_deltas") or [],
        "material_events": filtered.get("material_events") or [],
        "coverage": filtered.get("coverage") or run.get("coverage") or {},
        "notes": filtered.get("notes") or [],
        "evidence": evidence_briefs[:40],
        "verified_claim_seeds": claims or [],
        "instructions": {
            "return_schema": "ReportDocument",
            "no_pdf_html_css_markdown": True,
            "numbers_are_read_only": True,
            "cite_only_allowed_source_ids": True,
            "task_must_stay_scoped": True,
        },
    }


def validate_report_against_pack(doc: ReportDocument, pack: dict[str, Any], *, strict: bool = True) -> tuple[ReportDocument, list[dict[str, Any]]]:
    """Validate report against evidence pack. Returns (validated_doc, validation_events)."""
    allowed = set(pack.get("allowed_source_ids") or [])
    validation_events: list[dict[str, Any]] = []
    task_id = pack.get("analysis_task")
    
    original_findings_count = len(doc.findings)
    for finding in doc.findings:
        original_source_ids = list(finding.source_ids)
        if allowed:
            finding.source_ids = [sid for sid in finding.source_ids if sid in allowed]
        bad = [sid for sid in original_source_ids if sid and sid not in allowed]
        if bad:
            for sid in bad:
                validation_events.append({
                    "type": "source_id_filtered",
                    "finding_title": finding.title[:120],
                    "finding_category": finding.category,
                    "filtered_source_id": sid,
                    "reason": "source_id_not_in_allowed_pack",
                    "timestamp": datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
                })
        if bad and allowed and strict:
            raise ValueError(f"unsupported source ids: {bad}")
    
    # Force deterministic KPI values — model may not invent or alter arithmetic.
    kpi_rows = pack.get("kpi_calculations") or []
    forced: list[KpiComparison] = []
    for row in kpi_rows:
        forced.append(
            KpiComparison(
                metric=str(row.get("metric") or ""),
                unit=str(row.get("unit") or ""),
                current_display=str(row.get("current_display") or "—"),
                prior_display=str(row.get("prior_display") or "—"),
                current_period_label=str(row.get("current_period_label") or ""),
                prior_period_label=str(row.get("prior_period_label") or ""),
                delta_display=str(row.get("delta_display") or "—"),
                pct_change_display=str(row.get("pct_change_display") or "—"),
                comparable=bool(row.get("comparable")),
                current_accession=row.get("current_accession"),
                prior_accession=row.get("prior_accession"),
                current_form=row.get("current_form"),
                prior_form=row.get("prior_form"),
                current_fp=row.get("current_fp"),
                prior_fp=row.get("prior_fp"),
                current_duration_days=row.get("current_duration_days"),
                prior_duration_days=row.get("prior_duration_days"),
                duration_bucket=row.get("duration_bucket"),
            )
        )
    doc.kpi_comparisons = forced
    _RISK_FALSE_CLAIMS = re.compile(
        r"(no material risk(?:\s+changes?)?|"
        r"(?:no material changes?\s+to\s+(?:the\s+)?(?:company'?s\s+)?risk factors?)|"
        r"risk factors?\s+(?:were|are|remain)\s+(?:un)?changed|"
        r"item\s*1a|"
        r"(?<!accounting )(?<!market[- ])risk.{0,40}(?:unchanged|no.{0,12}change))",
        re.I,
    )
    _INFERENCE_MARKERS = re.compile(
        r"(durable demand|pricing power|margin drivers?|working[-\s]?capital tailwinds?|"
        r"strategic implications?|suggests that|implies that|appears to|"
        r"likely reflects|may indicate|interpretation)",
        re.I,
    )

    def _scrub_risk_falsehoods(text: str) -> str:
        if not text:
            return text
        # Drop whole sentences that generalize Item 1A / material risk changes.
        parts = re.split(r"(?<=[.!?])\s+", text)
        kept = [p for p in parts if p and not _RISK_FALSE_CLAIMS.search(p)]
        cleaned = " ".join(kept).strip()
        cleaned = _RISK_FALSE_CLAIMS.sub("", cleaned)
        return re.sub(r"\s{2,}", " ", cleaned).strip(" ,;")

    if task_id == "earnings_kpi":
        original_findings = list(doc.findings)
        doc.findings = [
            f
            for f in doc.findings
            if "item 1a" not in (f.title or "").lower()
            and "item 1a" not in (f.body or "").lower()
            and (f.category or "") != "risk_factor"
            and not _RISK_FALSE_CLAIMS.search(f.body or "")
            and not _RISK_FALSE_CLAIMS.search(f.title or "")
        ]
        removed = [f for f in original_findings if f not in doc.findings]
        for f in removed:
            validation_events.append({
                "type": "finding_removed",
                "finding_title": f.title[:120],
                "finding_category": f.category,
                "reason": "risk_false_claim_scrubbed",
                "timestamp": datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
            })
        doc.coverage_notes = [
            n for n in doc.coverage_notes
            if not _RISK_FALSE_CLAIMS.search(n)
        ]
        doc.executive_summary = _scrub_risk_falsehoods(doc.executive_summary) or (
            f"Earnings & KPI Review for {(pack.get('company') or {}).get('ticker') or 'the company'} "
            "using tagged financial facts and equal-duration prior comparables."
        )
        for f in doc.findings:
            f.body = _scrub_risk_falsehoods(f.body)
            f.title = _scrub_risk_falsehoods(f.title) or f.title
    if task_id == "risk_factor_changes":
        doc.kpi_comparisons = []
        item1a = (pack.get("coverage") or {}).get("item1A") if isinstance(pack.get("coverage"), dict) else None
        if isinstance(item1a, dict) and item1a.get("completeComparison") is False:
            note = item1a.get("note") or (
                "Risk comparison coverage is partial. Exact missing sections: "
                + ", ".join(item1a.get("missing") or ["unretrieved Item 1A subsections"])
                + ". This report should not be read as a complete risk-factor comparison."
            )
            if note not in doc.coverage_notes:
                doc.coverage_notes.append(str(note))
        for note in pack.get("notes") or []:
            text = str(note)
            if ("partial" in text.lower() or "item 1a" in text.lower() or "incorporat" in text.lower()) and text not in doc.coverage_notes:
                doc.coverage_notes.append(text)
    if task_id == "material_events":
        doc.kpi_comparisons = []
    if task_id == "regulatory_watch":
        doc.kpi_comparisons = []
    # Deduplicate analyst actions.
    seen: set[str] = set()
    actions = []
    for action in doc.analyst_actions:
        key = re.sub(r"\s+", " ", (action or "").strip().lower())
        if not key or key in seen:
            continue
        seen.add(key)
        actions.append(action.strip())
    doc.analyst_actions = actions[:8]
    if not doc.page_outline:
        doc.page_outline = list(TASK_OUTLINES.get(str(task_id), TASK_OUTLINES["executive_brief"]))
    if not doc.recommended_audience_roles:
        doc.recommended_audience_roles = list(TASK_ROLES.get(str(task_id), ["IR"]))
    # Ensure every pack source appears in appendix.
    existing = {s.source_id for s in doc.sources}
    for raw in pack.get("sources") or []:
        sid = raw.get("source_id")
        if sid and sid not in existing:
            doc.sources.append(SourceAppendixItem.model_validate(raw))
            existing.add(sid)
    # Sanitize internal identifiers from customer-facing text fields.
    doc = _sanitize_internal_ids(doc)
    # Enforce fact vs inference semantics.
    for f in doc.findings:
        # Why-it-matters is always interpretation — do not let it flip a verified fact.
        blob = f"{f.title} {f.body}"
        if _INFERENCE_MARKERS.search(blob) and f.fact_or_inference == "fact":
            f.fact_or_inference = "inference"
        if f.fact_or_inference == "inference" and f.status == "verified":
            f.status = "unverified"
    
    validation_events.append({
        "type": "validation_complete",
        "final_findings_count": len(doc.findings),
        "final_source_ids_total": sum(len(f.source_ids) for f in doc.findings),
        "timestamp": datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
    })
    
    return doc, validation_events


_INTERNAL_ID_PATTERNS = re.compile(
    r"(allowed_source_ids|filing-[a-z0-9\-]{8,}|kpi-prior-[a-z0-9\-]+|"
    r"kpi-cur-[a-z0-9\-]+|seed-[a-z0-9\-]+|return_schema|"
    r"no_pdf_html_css_markdown|numbers_are_read_only|"
    r"cite_only_allowed_source_ids|task_must_stay_scoped)",
    re.I,
)


def _sanitize_internal_ids(doc: ReportDocument) -> ReportDocument:
    """Strip internal schema keys and IDs from all customer-visible text."""
    def _clean(text: str) -> str:
        return _INTERNAL_ID_PATTERNS.sub("", text).strip()

    doc.executive_summary = _clean(doc.executive_summary)
    for f in doc.findings:
        f.title = _clean(f.title)
        f.body = _clean(f.body)
        f.why_it_matters = _clean(f.why_it_matters)
        f.excerpt = _clean(f.excerpt)
    doc.analyst_actions = [_clean(a) for a in doc.analyst_actions if _clean(a)]
    doc.coverage_notes = [_clean(n) for n in doc.coverage_notes if _clean(n)]
    return doc


def build_deterministic_report(pack: dict[str, Any], *, strict: bool = True) -> ReportDocument:
    company = pack.get("company") or {}
    task_id = normalize_analysis_type(pack.get("analysis_task"))
    task = task_card(task_id)
    findings: list[FindingBlock] = []
    for seed in pack.get("verified_claim_seeds") or []:
        text = str(seed.get("text") or "").strip()
        if not text:
            continue
        if task_id == "earnings_kpi" and "item 1a" in text.lower():
            continue
        is_xbrl = any(b.get("state") == "xbrl_verified" for b in (seed.get("badges") or []))
        is_fact = is_xbrl or seed.get("whyItMattersKind") == "fact"
        findings.append(
            FindingBlock(
                title=text[:120],
                body=text,
                why_it_matters=str(seed.get("whyItMatters") or ""),
                fact_or_inference="fact" if is_fact else "inference",
                confidence="high" if is_xbrl else "medium",
                source_ids=[
                    c.get("id")
                    for c in (seed.get("citations") or [])
                    if c.get("id") and c.get("id") in set(pack.get("allowed_source_ids") or [])
                ]
                or [
                    c.get("id")
                    for c in (seed.get("citations") or [])
                    if c.get("id")
                ],
                status=(
                    "conflicting"
                    if any(b.get("state") == "conflicting" for b in (seed.get("badges") or []))
                    else "verified"
                    if is_fact
                    else "unverified"
                ),
                category="risk_factor" if "item 1a" in text.lower() else None,
                severity=str(seed.get("severity") or "medium"),  # type: ignore[arg-type]
                excerpt=((seed.get("citations") or [{}])[0].get("excerpt") or "")[:280],
            )
        )
    for delta in pack.get("risk_deltas") or []:
        if task_id not in {"risk_factor_changes", "executive_brief"}:
            break
        themes = delta.get("themeLabels") or []
        theme_line = f" Themes: {', '.join(themes)}." if themes else ""
        findings.append(
            FindingBlock(
                title=f"{str(delta.get('changeType') or 'changed').title()} · {delta.get('heading') or 'Item 1A'}",
                body=str(delta.get("excerpt") or "Risk factor language changed versus the comparable filing.") + theme_line,
                why_it_matters="Added or rewritten risk language can signal a new exposure or a drafting cleanup.",
                fact_or_inference="fact",
                confidence="high",
                source_ids=[
                    sid
                    for sid in [
                        delta.get("evidenceId"),
                        f"src-{delta.get('accession')}" if delta.get("accession") else None,
                    ]
                    if sid and sid in set(pack.get("allowed_source_ids") or [])
                ]
                or ([delta.get("evidenceId")] if delta.get("evidenceId") else []),
                status="verified",
                category=str(delta.get("changeType") or "modified"),
                severity="high",
                excerpt=str(delta.get("excerpt") or "")[:280],
            )
        )
    for event in pack.get("material_events") or []:
        if task_id not in {"material_events", "executive_brief"}:
            break
        findings.append(
            FindingBlock(
                title=f"8-K Item {event.get('item') or ''} · {event.get('event') or 'Current report'}",
                body=str(event.get("significance") or event.get("event") or "Current report item disclosed."),
                why_it_matters="Current reports can change near-term event risk even when financial statements are unchanged.",
                fact_or_inference="fact",
                confidence="high",
                source_ids=[event.get("evidenceId")] if event.get("evidenceId") else [],
                status="verified",
                category="material_event",
                severity="high",
            )
        )
    coverage = pack.get("coverage") or {}
    fr = coverage.get("federalRegister") if isinstance(coverage, dict) else None
    coverage_notes: list[str] = []
    if task_id == "regulatory_watch" and fr and fr.get("status") == "empty":
        coverage_notes.append(
            "Federal Register coverage: no relevant notices were found in the lookback window. "
            "This is coverage metadata, not a risk finding."
        )
    if task_id == "risk_factor_changes":
        risk_deltas = pack.get("risk_deltas") or []
        item1a = coverage.get("item1A") if isinstance(coverage, dict) else None
        if isinstance(item1a, dict) and item1a.get("completeComparison") is False:
            coverage_notes.append(
                str(
                    item1a.get("note")
                    or (
                        "Risk comparison coverage is partial. Exact missing sections: "
                        + ", ".join(item1a.get("missing") or ["unretrieved Item 1A subsections"])
                        + ". This report should not be read as a complete risk-factor comparison."
                    )
                )
            )
        for note in pack.get("notes") or []:
            text = str(note)
            if text and text not in coverage_notes and (
                "partial" in text.lower() or "item 1a" in text.lower() or "incorporat" in text.lower()
            ):
                coverage_notes.append(text)
        if risk_deltas:
            headings = [d.get("heading") or "Item 1A" for d in risk_deltas]
            theme_set: list[str] = []
            for d in risk_deltas:
                for label in d.get("themeLabels") or []:
                    if label not in theme_set:
                        theme_set.append(label)
            theme_bit = f" Substantive themes evidenced: {', '.join(theme_set)}." if theme_set else ""
            coverage_notes.append(
                f"Risk factor comparison covers {len(risk_deltas)} Item 1A comparison(s): "
                f"{', '.join(headings[:6])}.{theme_bit}"
            )
            if isinstance(item1a, dict) and item1a.get("completeComparison") is not True:
                coverage_notes.append(
                    "This report should not be described as a complete risk-factor comparison "
                    "until current 10-Q, referenced prior 10-Q, and annual 10-K Item 1A are all retrieved."
                )
        else:
            coverage_notes.append(
                "No Item 1A risk factor changes were detected between the retrieved filings. "
                "If the filing contains newly added subsections, they may not have been captured. "
                "This is not a complete risk-factor comparison unless all three Item 1A sources were retrieved."
            )
    kpi = [
        KpiComparison(
            metric=str(r.get("metric") or ""),
            current_display=str(r.get("current_display") or "—"),
            prior_display=str(r.get("prior_display") or "—"),
            current_period_label=str(r.get("current_period_label") or ""),
            prior_period_label=str(r.get("prior_period_label") or ""),
            delta_display=str(r.get("delta_display") or "—"),
            pct_change_display=str(r.get("pct_change_display") or "—"),
            comparable=bool(r.get("comparable")),
            current_accession=r.get("current_accession"),
            prior_accession=r.get("prior_accession"),
        )
        for r in (pack.get("kpi_calculations") or [])
    ]
    if task_id not in {"earnings_kpi", "executive_brief"}:
        kpi = []
    summary_bits = [
        f"{task['title']} for {company.get('ticker') or 'the selected company'}.",
    ]
    if kpi:
        comparable_n = sum(1 for row in kpi if row.comparable)
        summary_bits.append(f"{comparable_n} of {len(kpi)} KPI rows have an equal-duration comparable period.")
    if findings:
        summary_bits.append(f"{len(findings)} evidence-linked findings are ready for review.")
    if coverage_notes:
        summary_bits.append(coverage_notes[0])
    actions = []
    for finding in findings[:5]:
        if finding.fact_or_inference == "inference" or finding.status == "conflicting":
            actions.append(f"Confirm: {finding.title[:140]}")
    if not actions:
        actions = [
            "Confirm whether management commentary restates these verified points.",
            "Check whether the next filing updates the same section or metric.",
        ]
    doc = ReportDocument(
        meta=ReportMeta(
            company_name=str(company.get("name") or company.get("ticker") or "Company"),
            ticker=str(company.get("ticker") or ""),
            cik=str(company.get("cik") or ""),
            analysis_type=task_id,
            analysis_title=task["title"],
            comparison_mode=str(pack.get("comparison_mode") or "prior_comparable"),
            generated_at=_now(),
            analysis_kind="sample",
            audience_roles=list(TASK_ROLES.get(task_id, ["IR"])),
        ),
        executive_summary=" ".join(summary_bits),
        kpi_comparisons=kpi,
        findings=findings[:12],
        analyst_actions=actions[:6],
        recommended_audience_roles=list(TASK_ROLES.get(task_id, ["IR"])),
        sources=[SourceAppendixItem.model_validate(s) for s in (pack.get("sources") or [])],
        coverage_notes=coverage_notes,
        page_outline=list(TASK_OUTLINES.get(task_id, TASK_OUTLINES["executive_brief"])),
    )
    doc, _events = validate_report_against_pack(doc, pack, strict=strict)
    if _events:
        doc.coverage_notes = list(doc.coverage_notes or []) + [
            f"Validation: {e['type']} - {e.get('reason', '')}" for e in _events if e['type'] != 'validation_complete'
        ]
    return doc


def report_to_briefing(doc: ReportDocument, *, run_id: str) -> dict[str, Any]:
    source_by_id = {s.source_id: s for s in doc.sources}

    def _customer_citation(sid: str, finding: FindingBlock) -> dict[str, Any]:
        src = source_by_id.get(sid)
        label = (src.label if src else None) or (src.form if src else None) or "Source"
        accession = (src.accession if src else None) or ""
        url = (src.url if src else None) or ""
        # Never expose filing-*/kpi-* internal ids to the customer UI.
        display_id = accession or label
        return {
            "id": display_id,
            "label": label,
            "source": accession or label,
            "type": "edgar_html",
            "section": (src.label if src else "") or "",
            "url": url,
            "excerpt": finding.excerpt or finding.body[:280],
            "cik": doc.meta.cik,
        }

    claims = []
    for idx, finding in enumerate(doc.findings, start=1):
        is_inference = finding.fact_or_inference == "inference"
        if is_inference:
            rationale = f"Source-supported inference · {finding.confidence} confidence"
            badge_state = "source_supported"
        elif finding.status == "conflicting":
            rationale = f"Conflicting evidence · {finding.confidence} confidence"
            badge_state = "conflicting"
        elif finding.status == "verified":
            rationale = f"Verified source fact · {finding.confidence} confidence"
            badge_state = (
                "xbrl_verified"
                if any(kw in finding.body.lower() for kw in ("revenue", "income", "eps", "earnings"))
                else "source_supported"
            )
        else:
            rationale = f"Unverified · {finding.confidence} confidence"
            badge_state = "unverified"
        claims.append(
            {
                "id": f"clm-{idx}",
                "company": doc.meta.ticker,
                "cik": doc.meta.cik,
                "severity": finding.severity,
                "priorityRationale": rationale,
                "text": finding.body or finding.title,
                "whyItMatters": finding.why_it_matters,
                "whyItMattersKind": "inference",  # Why-it-matters is always interpretation
                "followUps": [a for a in doc.analyst_actions if finding.title[:40].lower() in a.lower()][:2],
                "badges": [{"state": badge_state, "count": 1}],
                "citations": [
                    _customer_citation(sid, finding)
                    for sid in finding.source_ids
                    if sid
                ],
            }
        )
    kpi_rows = [
        {
            "metric": row.metric,
            "unit": row.unit,
            "currentValue": None,
            "priorValue": None,
            "currentDisplay": row.current_display,
            "priorDisplay": row.prior_display,
            "currentPeriodLabel": row.current_period_label,
            "priorPeriodLabel": row.prior_period_label,
            "deltaDisplay": row.delta_display,
            "pctChangeDisplay": row.pct_change_display,
            "comparable": row.comparable,
            "currentAccession": row.current_accession,
            "priorAccession": row.prior_accession,
            "currentForm": row.current_form,
            "priorForm": row.prior_form,
            "currentDurationDays": row.current_duration_days,
            "priorDurationDays": row.prior_duration_days,
            "currentFp": row.current_fp,
            "priorFp": row.prior_fp,
            "verified": True,
        }
        for row in doc.kpi_comparisons
    ]
    customer_sources = []
    for s in doc.sources:
        customer_sources.append(
            {
                "label": s.label,
                "form": s.form,
                "filingDate": s.filing_date,
                "accession": s.accession,
                "url": s.url,
                "role": {
                    "current": "Current filing",
                    "comparable": "Prior comparable",
                    "contextual": "Reference material",
                    "federal_register": "Federal Register",
                    "other": "Source",
                }.get(s.role, str(s.role).replace("_", " ").title()),
            }
        )
    return {
        "runId": run_id,
        "title": f"{doc.meta.analysis_title} · {doc.meta.ticker}",
        "generatedAt": doc.meta.generated_at,
        "executiveSummary": doc.executive_summary,
        "claims": claims,
        "analysisType": doc.meta.analysis_type,
        "analysisTitle": doc.meta.analysis_title,
        "comparisonPeriod": doc.meta.comparison_mode,
        "analysisKind": doc.meta.analysis_kind,
        "kpiRows": kpi_rows,
        "reportDocument": doc.model_dump_customer(),
        "recommendedAudienceRoles": [
            {
                "FP&A": "Corporate Finance",
                "CFO": "Chief Financial Officer",
                "IR": "Equity Analyst",
                "Legal": "Legal Counsel",
                "Compliance": "Risk & Compliance",
            }.get(r, r)
            for r in doc.recommended_audience_roles
        ],
        "analystActions": doc.analyst_actions,
        "coverageNotes": doc.coverage_notes,
        "sources": customer_sources,
    }


def report_from_briefing(briefing: dict[str, Any], run: dict[str, Any] | None = None) -> ReportDocument:
    run = run or {}
    if briefing.get("reportDocument"):
        doc = ReportDocument.model_validate(briefing["reportDocument"])
        if run.get("dataSource") == "live":
            doc.meta.analysis_kind = "live"
        return doc
    pack = {
        "company": {
            "name": (run.get("companyDetails") or [{}])[0].get("name")
            if run.get("companyDetails")
            else (run.get("companies") or ["Company"])[0],
            "ticker": (run.get("companies") or [""])[0],
            "cik": pad_cik((run.get("ciks") or [None])[0]) if (run.get("ciks") or [None])[0] else "",
        },
        "analysis_task": briefing.get("analysisType") or run.get("analysisType") or "executive_brief",
        "comparison_mode": briefing.get("comparisonPeriod") or run.get("comparisonPeriod") or "prior_comparable",
        "kpi_calculations": [
            {
                "metric": r.get("metric"),
                "current_display": r.get("currentDisplay") or format_financial(r.get("currentValue"), r.get("unit"), metric=r.get("metric")),
                "prior_display": r.get("priorDisplay") or format_financial(r.get("priorValue"), r.get("unit"), metric=r.get("metric")),
                "current_period_label": r.get("currentPeriodLabel") or str(r.get("currentPeriod") or ""),
                "prior_period_label": r.get("priorPeriodLabel") or str(r.get("priorPeriod") or ""),
                "delta_display": r.get("deltaDisplay") or format_delta(r.get("delta"), r.get("unit"), metric=r.get("metric")),
                "pct_change_display": r.get("pctChangeDisplay") or format_pct(r.get("pctChange")),
                "comparable": r.get("comparable", r.get("priorValue") is not None),
                "current_accession": r.get("currentAccession"),
                "prior_accession": r.get("priorAccession"),
            }
            for r in (briefing.get("kpiRows") or [])
        ],
        "risk_deltas": briefing.get("riskDeltas") or [],
        "material_events": briefing.get("materialEvents") or [],
        "coverage": briefing.get("coverage") or {},
        "verified_claim_seeds": briefing.get("claims") or [],
        "sources": briefing.get("sources")
        or [
            {
                "source_id": f"filing-{f.get('accession')}",
                "form": f.get("form"),
                "filing_date": f.get("filingDate"),
                "accession": f.get("accession"),
                "url": f.get("url"),
                "role": "current",
                "label": f.get("form"),
                "cik": f.get("cik"),
            }
            for f in (run.get("liveFilings") or [])
        ],
        "allowed_source_ids": [],
    }
    pack["allowed_source_ids"] = [s.get("source_id") for s in pack["sources"] if s.get("source_id")]
    doc = build_deterministic_report(pack, strict=False)
    doc.meta.analysis_kind = "live" if run.get("dataSource") == "live" else "sample"
    if briefing.get("executiveSummary"):
        doc.executive_summary = briefing["executiveSummary"]
    return doc
