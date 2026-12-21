"""Live official-source collection for company analysis (CIK-canonical)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

from app.config import get_settings
from app.schemas.analysis_tasks import normalize_analysis_type, task_card
from app.security.sanitize import sanitize_text
from app.services.chunking import budget_context, map_reduce_sections
from app.services.diff import readable_change_excerpt, section_aligned_diff
from app.services.edgar import EdgarClient, Filing
from app.services.federal_register import FederalRegisterClient
from app.services.kpi import build_kpi_rows
from app.services.parser import parse_html_filing
from app.services.risk_themes import (
    detect_incorporation_boilerplate,
    enrich_risk_delta,
    thematic_excerpt,
    theme_coverage_note,
    theme_hits,
)
from app.services.source_ref import (
    archive_document_url,
    assert_run_cik_matches_sources,
    build_source_ref,
    clean_excerpt,
    is_substantive_section,
    pad_cik,
    section_label_matches_excerpt,
)


def _now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


@dataclass
class EvidenceItem:
    evidence_id: str
    source_type: str
    source_url: str
    filing_form: str | None
    filing_date: str | None
    accession: str | None
    document_number: str | None
    retrieved_at: str
    excerpt: str
    company: str | None = None
    label: str | None = None
    cik: str | None = None
    report_period: str | None = None
    content_hash: str | None = None
    section: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "evidenceId": self.evidence_id,
            "sourceType": self.source_type,
            "sourceUrl": self.source_url,
            "directUrl": self.source_url,
            "filingForm": self.filing_form,
            "filingDate": self.filing_date,
            "accession": self.accession,
            "documentNumber": self.document_number,
            "retrievedAt": self.retrieved_at,
            "excerpt": self.excerpt,
            "company": self.company,
            "label": self.label,
            "cik": self.cik,
            "reportPeriod": self.report_period,
            "contentHash": self.content_hash,
            "section": self.section,
        }

    def as_source_ref(self) -> dict[str, Any]:
        return {
            "cik": self.cik,
            "ticker": self.company,
            "accession": self.accession,
            "form": self.filing_form,
            "filingDate": self.filing_date,
            "reportPeriod": self.report_period,
            "directUrl": self.source_url,
            "section": self.section or self.label,
            "excerpt": self.excerpt,
            "contentHash": self.content_hash,
            "sourceType": self.source_type,
            "documentNumber": self.document_number,
            "label": self.label,
        }


@dataclass
class LiveCollection:
    tickers: list[str]
    companies: list[dict[str, Any]]
    filings: list[dict[str, Any]] = field(default_factory=list)
    federal_register: list[dict[str, Any]] = field(default_factory=list)
    evidence: dict[str, EvidenceItem] = field(default_factory=dict)
    changes: list[Any] = field(default_factory=list)
    xbrl_facts: list[dict[str, Any]] = field(default_factory=list)
    kpi_rows: list[dict[str, Any]] = field(default_factory=list)
    risk_deltas: list[dict[str, Any]] = field(default_factory=list)
    material_events: list[dict[str, Any]] = field(default_factory=list)
    coverage: dict[str, Any] = field(default_factory=dict)
    analyst_payload: str = ""
    fr_payload: str = ""
    retrieved_at: str = field(default_factory=_now)
    notes: list[str] = field(default_factory=list)
    analysis_type: str = "executive_brief"
    evidence_rejections: dict[str, int] = field(default_factory=dict)

    @property
    def filing_count(self) -> int:
        return len(self.filings)

    @property
    def fr_count(self) -> int:
        return len(self.federal_register)


class LiveCollector:
    def __init__(self) -> None:
        self.edgar = EdgarClient()
        self.fr = FederalRegisterClient()

    def _add_evidence(
        self,
        bag: dict[str, EvidenceItem],
        *,
        cik: str,
        source_type: str,
        source_url: str,
        excerpt: str,
        filing_form: str | None = None,
        filing_date: str | None = None,
        accession: str | None = None,
        document_number: str | None = None,
        company: str | None = None,
        label: str | None = None,
        section: str | None = None,
        report_period: str | None = None,
    ) -> EvidenceItem | None:
        # Pre-validate required fields before building source ref
        if not cik or not str(cik).strip():
            self._log_evidence_rejection("missing_cik", source_type, source_url)
            return None
        if not source_url or not str(source_url).strip():
            self._log_evidence_rejection("missing_url", source_type, source_url)
            return None
        if not excerpt or not str(excerpt).strip():
            self._log_evidence_rejection("missing_excerpt", source_type, source_url)
            return None
        try:
            ref = build_source_ref(
                cik=cik,
                accession=accession,
                form=filing_form,
                filing_date=filing_date,
                report_period=report_period,
                direct_url=source_url,
                section=section or label,
                excerpt=excerpt,
                company_ticker=company,
                source_type=source_type,
                document_number=document_number,
                label=label,
            )
        except ValueError as exc:
            self._log_evidence_rejection(str(exc), source_type, source_url)
            return None
        item = EvidenceItem(
            evidence_id=f"ev-{uuid4().hex[:10]}",
            source_type=source_type,
            source_url=ref["directUrl"],
            filing_form=filing_form,
            filing_date=filing_date,
            accession=accession,
            document_number=document_number,
            retrieved_at=_now(),
            excerpt=ref["excerpt"],
            company=company,
            label=ref["label"],
            cik=ref["cik"],
            report_period=report_period,
            content_hash=ref["contentHash"],
            section=ref.get("section"),
        )
        bag[item.evidence_id] = item
        return item

    def _log_evidence_rejection(self, reason: str, source_type: str, source_url: str, result: LiveCollection | None = None) -> None:
        """Log evidence rejection for observability."""
        key = f"{source_type}:{reason}"
        if result is not None:
            result.evidence_rejections[key] = result.evidence_rejections.get(key, 0) + 1

    async def _pair_filings(self, filings: list[Filing], forms: set[str]) -> list[tuple[Filing, Filing | None]]:
        by_form: dict[str, list[Filing]] = {}
        for filing in filings:
            if filing.form not in forms:
                continue
            by_form.setdefault(filing.form, []).append(filing)
        pairs: list[tuple[Filing, Filing | None]] = []
        for _form, rows in by_form.items():
            ordered = sorted(rows, key=lambda f: f.filing_date, reverse=True)
            latest = ordered[0]
            prior = ordered[1] if len(ordered) > 1 else None
            pairs.append((latest, prior))
        return pairs

    async def _load_item_1a(
        self,
        *,
        cik: str,
        filing: Filing,
    ) -> tuple[str | None, Any | None, str | None]:
        """Return (url, ParsedSection|None, error_note)."""
        if not filing.primary_document:
            return None, None, f"missing primary document for {filing.accession}"
        url = archive_document_url(cik, filing.accession, filing.primary_document)
        if not url:
            return None, None, f"missing archive URL for {filing.accession}"
        try:
            html = await self.edgar.download_html(cik, filing.accession, filing.primary_document)
        except Exception as exc:
            return url, None, f"document unavailable ({exc})"
        sections = parse_html_filing(html, form=filing.form)
        item_1a = next(
            (
                s
                for s in sections
                if (s.item_code or "").upper() == "1A" or "1A" in (s.heading or "").upper()
            ),
            None,
        )
        return url, item_1a, None

    async def _collect_risk_item_1a_trio(
        self,
        *,
        result: LiveCollection,
        cik: str,
        ticker: str,
        filings: list[Filing],
        section_summaries: list[tuple[str, str]],
    ) -> None:
        """Retrieve and compare Item 1A from current 10-Q, prior 10-Q, and latest 10-K."""
        ten_qs = sorted(
            [f for f in filings if f.form == "10-Q"],
            key=lambda f: f.filing_date,
            reverse=True,
        )
        ten_ks = sorted(
            [f for f in filings if f.form == "10-K"],
            key=lambda f: f.filing_date,
            reverse=True,
        )
        current_q = ten_qs[0] if ten_qs else None
        prior_q = ten_qs[1] if len(ten_qs) > 1 else None
        annual = ten_ks[0] if ten_ks else None
        if not current_q:
            result.notes.append(f"{ticker}: no 10-Q available for Item 1A comparison.")
            result.coverage["item1A"] = {
                "status": "incomplete",
                "missing": ["current_10q_item_1a"],
            }
            return

        loaded: dict[str, dict[str, Any]] = {}
        for role, filing in (
            ("current_10q", current_q),
            ("prior_10q", prior_q),
            ("annual_10k", annual),
        ):
            if filing is None:
                loaded[role] = {"filing": None, "url": None, "section": None, "error": "not available"}
                continue
            url, section, err = await self._load_item_1a(cik=cik, filing=filing)
            loaded[role] = {
                "filing": filing,
                "url": url,
                "section": section,
                "error": err,
                "text": (section.text if section else "") or "",
            }
            if url and filing:
                result.filings.append(
                    {
                        "ticker": ticker,
                        "cik": cik,
                        "form": filing.form,
                        "filingDate": filing.filing_date,
                        "accession": filing.accession,
                        "url": url,
                        "role": (
                            "current"
                            if role == "current_10q"
                            else "contextual"
                            if role == "prior_10q"
                            else "comparable"
                        ),
                        "roleLabel": (
                            "Current 10-Q (Item 1A)"
                            if role == "current_10q"
                            else "Referenced prior 10-Q (Item 1A)"
                            if role == "prior_10q"
                            else "FY annual 10-K (Item 1A baseline)"
                        ),
                    }
                )

        missing_sections: list[str] = []
        for role, label in (
            ("current_10q", "current Q3/Q period 10-Q Item 1A"),
            ("prior_10q", "referenced prior 10-Q Item 1A"),
            ("annual_10k", "FY 10-K Item 1A"),
        ):
            entry = loaded.get(role) or {}
            text = entry.get("text") or ""
            if not entry.get("filing"):
                missing_sections.append(label)
            elif not text or len(text) < 120:
                missing_sections.append(label)

        current_text = (loaded.get("current_10q") or {}).get("text") or ""
        prior_text = (loaded.get("prior_10q") or {}).get("text") or ""
        annual_text = (loaded.get("annual_10k") or {}).get("text") or ""

        # If current 10-Q Item 1A is incorporation boilerplate, still keep it, but
        # treat the referenced prior 10-Q as the substantive quarterly risk text.
        current_is_boilerplate = bool(current_text) and (
            detect_incorporation_boilerplate(current_text) or len(current_text) < 900
        )
        substantive_quarterly = prior_text if current_is_boilerplate and prior_text else current_text
        substantive_role = "prior_10q" if substantive_quarterly is prior_text and prior_text else "current_10q"

        # Evidence for each retrieved Item 1A body.
        for role, label in (
            ("current_10q", "Item 1A current 10-Q"),
            ("prior_10q", "Item 1A referenced prior 10-Q"),
            ("annual_10k", "Item 1A annual 10-K"),
        ):
            entry = loaded.get(role) or {}
            text = entry.get("text") or ""
            filing = entry.get("filing")
            url = entry.get("url")
            if not filing or not url or not text:
                continue
            excerpt = text if section_label_matches_excerpt("Item 1A", text) else f"Item 1A. {text}"
            evidence = self._add_evidence(
                result.evidence,
                cik=cik,
                source_type="edgar_html",
                source_url=url,
                excerpt=excerpt,
                filing_form=filing.form,
                filing_date=filing.filing_date,
                accession=filing.accession,
                company=ticker,
                label=f"{filing.form} {label}",
                section="Item 1A",
                result=result,
            )
            if evidence:
                section_summaries.append(
                    (
                        f"{ticker} {label}",
                        f"[evidence:{evidence.evidence_id}]\n{clean_excerpt(text, max_chars=2200)}",
                    )
                )
                entry["evidenceId"] = evidence.evidence_id

        comparisons: list[tuple[str, str, str, str]] = []
        if substantive_quarterly and annual_text:
            comparisons.append(
                (
                    "modified",
                    "Item 1A vs annual 10-K",
                    annual_text,
                    substantive_quarterly,
                )
            )
        if current_text and prior_text and current_text != prior_text:
            comparisons.append(
                (
                    "modified",
                    "Item 1A current 10-Q vs prior 10-Q",
                    prior_text,
                    current_text,
                )
            )
        elif current_is_boilerplate and prior_text and annual_text:
            # Explicitly record that Q3 incorporates Q2 by reference and compare Q2 vs 10-K.
            comparisons.append(
                (
                    "modified",
                    "Item 1A (incorporated prior 10-Q) vs annual 10-K",
                    annual_text,
                    prior_text,
                )
            )

        for change_type, heading, old_text, new_text in comparisons:
            diff_excerpt = readable_change_excerpt(
                change_type=change_type,
                old_text=old_text,
                new_text=new_text,
                max_chars=900,
            )
            themed = thematic_excerpt(new_text, max_chars=1600)
            # Prefer thematic sentences from the substantive Item 1A body over
            # boilerplate-first sentence diffs.
            if len(theme_hits(themed)) >= len(theme_hits(diff_excerpt)):
                excerpt = f"{themed} | Change summary: {diff_excerpt}"
            else:
                excerpt = f"{diff_excerpt} | Thematic detail: {themed}" if themed else diff_excerpt
            excerpt = clean_excerpt(excerpt, max_chars=2200)
            src_entry = loaded.get(substantive_role) or loaded.get("current_10q") or {}
            prior_entry = loaded.get("annual_10k") or loaded.get("prior_10q") or {}
            evidence_id = src_entry.get("evidenceId")
            delta = enrich_risk_delta(
                {
                    "changeType": change_type,
                    "heading": heading,
                    "excerpt": excerpt,
                    "evidenceId": evidence_id,
                    "url": src_entry.get("url"),
                    "priorUrl": prior_entry.get("url"),
                    "cik": cik,
                    "accession": getattr(src_entry.get("filing"), "accession", None),
                    "priorAccession": getattr(prior_entry.get("filing"), "accession", None),
                    "filingDate": getattr(src_entry.get("filing"), "filing_date", None),
                    "filingsCompared": {
                        "current_10q": getattr((loaded.get("current_10q") or {}).get("filing"), "accession", None),
                        "prior_10q": getattr((loaded.get("prior_10q") or {}).get("filing"), "accession", None),
                        "annual_10k": getattr((loaded.get("annual_10k") or {}).get("filing"), "accession", None),
                    },
                }
            )
            result.risk_deltas.append(delta)
            if evidence_id:
                section_summaries.append(
                    (
                        f"{ticker} risk delta {heading}",
                        f"[evidence:{evidence_id}]\n{clean_excerpt(delta['excerpt'], max_chars=2200)}",
                    )
                )

        combined = " ".join(
            filter(
                None,
                [
                    current_text,
                    prior_text,
                    annual_text,
                    " ".join(d.get("excerpt") or "" for d in result.risk_deltas),
                ],
            )
        )
        coverage_note = theme_coverage_note(combined)
        if missing_sections:
            result.notes.append(
                f"{ticker}: Risk comparison coverage is partial. Missing sections: "
                + "; ".join(missing_sections)
                + ". This report should not be read as a complete risk-factor comparison."
            )
            result.coverage["item1A"] = {
                "status": "partial",
                "missing": missing_sections,
                "completeComparison": False,
            }
        elif coverage_note:
            result.notes.append(f"{ticker}: {coverage_note}")
            result.coverage["item1A"] = {
                "status": "partial",
                "completeComparison": False,
                "note": coverage_note,
            }
        else:
            result.coverage["item1A"] = {
                "status": "complete",
                "completeComparison": True,
                "filings": {
                    "current_10q": getattr(current_q, "accession", None),
                    "prior_10q": getattr(prior_q, "accession", None) if prior_q else None,
                    "annual_10k": getattr(annual, "accession", None) if annual else None,
                },
            }
        if current_is_boilerplate:
            result.notes.append(
                f"{ticker}: Current 10-Q Item 1A appears to incorporate prior-period risk factors "
                "by reference; substantive quarterly Item 1A language was taken from the referenced "
                "prior 10-Q and compared against the annual 10-K baseline."
            )

    async def collect_companies(
        self,
        companies: list[dict[str, Any]],
        *,
        analysis_type: str | None = None,
        comparison_period: str | None = None,
    ) -> LiveCollection:
        settings = get_settings()
        task = task_card(normalize_analysis_type(analysis_type))
        forms = set(task["forms"])
        focus_sections = {str(s).upper() for s in task["sections"]}
        lookback = max(3, int(settings.live_lookback_months or 18))
        since = (datetime.now(UTC) - timedelta(days=30 * lookback)).date().isoformat()
        comparison = comparison_period or task.get("comparison_default") or "prior_comparable"
        result = LiveCollection(
            tickers=[c["ticker"] for c in companies],
            companies=companies,
            retrieved_at=_now(),
            analysis_type=task["id"],
        )
        section_summaries: list[tuple[str, str]] = []
        fr_bits: list[str] = []
        run_ciks = {pad_cik(c["cik"]) for c in companies}

        for company in companies:
            cik = pad_cik(company["cik"])
            ticker = company["ticker"]
            name = company.get("name") or ticker
            try:
                filings = await self.edgar.filing_list(cik, forms=forms, limit=40, since=since)
            except Exception as exc:
                result.notes.append(f"{ticker}: filings unavailable ({exc})")
                filings = []

            # Enforce submissions CIK identity.
            for filing in filings:
                if pad_cik(filing.cik) != cik:
                    raise RuntimeError(
                        f"EDGAR returned filing CIK {filing.cik} for requested company CIK {cik}"
                    )

            if task["id"] == "risk_factor_changes":
                await self._collect_risk_item_1a_trio(
                    result=result,
                    cik=cik,
                    ticker=ticker,
                    filings=filings,
                    section_summaries=section_summaries,
                )
                # Risk task uses dedicated Item 1A trio retrieval; skip form pairing.
                continue

            pairs = await self._pair_filings(filings, forms)
            for latest, prior in pairs:
                if not latest.primary_document:
                    continue
                url = archive_document_url(cik, latest.accession, latest.primary_document)
                if not url:
                    result.notes.append(f"{ticker} {latest.form}: missing primary document URL")
                    continue
                try:
                    html_new = await self.edgar.download_html(cik, latest.accession, latest.primary_document)
                except Exception as exc:
                    result.notes.append(f"{ticker} {latest.form}: document unavailable ({exc})")
                    continue
                sections_new = parse_html_filing(html_new, form=latest.form)
                sections_old: list[Any] = []
                if prior and prior.primary_document:
                    try:
                        html_old = await self.edgar.download_html(cik, prior.accession, prior.primary_document)
                        sections_old = parse_html_filing(html_old, form=prior.form)
                    except Exception:
                        sections_old = []

                focus = [
                    s
                    for s in sections_new
                    if (s.item_code or "").upper() in focus_sections and is_substantive_section(s.text)
                ]
                if not focus:
                    focus = [s for s in sections_new if is_substantive_section(s.text)][:3]
                if task["id"] == "earnings_kpi":
                    focus = [
                        s
                        for s in focus
                        if (s.item_code or "").upper() not in {"1A"}
                        and "1A" not in (s.heading or "").upper()
                    ]

                for section in focus[:6]:
                    section_label = f"Item {section.item_code}" if section.item_code else section.heading[:80]
                    excerpt = section.text
                    if not section_label_matches_excerpt(section_label, excerpt):
                        excerpt = f"{section_label}. {excerpt}"
                    evidence = self._add_evidence(
                        result.evidence,
                        cik=cik,
                        source_type="edgar_html",
                        source_url=url,
                        excerpt=excerpt,
                        filing_form=latest.form,
                        filing_date=latest.filing_date,
                        accession=latest.accession,
                        company=ticker,
                        label=f"{latest.form} {section_label}",
                        section=section_label,
                        result=result,
                    )
                    if not evidence:
                        continue
                    section_summaries.append(
                        (
                            f"{ticker} {latest.form} {section_label}",
                            f"[evidence:{evidence.evidence_id}]\n{clean_excerpt(section.text, max_chars=1800)}",
                        )
                    )
                    if latest.form == "8-K":
                        result.material_events.append(
                            {
                                "item": section.item_code,
                                "event": section.heading[:160],
                                "date": latest.filing_date,
                                "significance": "Current report item disclosed in an 8-K.",
                                "evidenceId": evidence.evidence_id,
                                "url": url,
                                "cik": cik,
                                "accession": latest.accession,
                            }
                        )

                if sections_old:
                    changes = section_aligned_diff(sections_old, sections_new)
                    result.changes.extend(changes)
                    for change in changes[:8]:
                        if change.change_type not in {"modified", "added", "removed"}:
                            continue
                        excerpt = change.diff or ""
                        if not excerpt:
                            continue
                        # Reject residual unified-diff markers if any older path produced them.
                        if "@@" in excerpt or ("---" in excerpt and "+++" in excerpt):
                            excerpt = readable_change_excerpt(
                                change_type=change.change_type,
                                old_text=change.old_text or change.before,
                                new_text=change.new_text or change.after,
                            )
                        if not is_substantive_section(excerpt, min_chars=40):
                            continue
                        section_label = change.heading[:80]
                        if not section_label_matches_excerpt(section_label, excerpt):
                            excerpt = f"{section_label}. {excerpt}"
                        evidence = self._add_evidence(
                            result.evidence,
                            cik=cik,
                            source_type="edgar_html",
                            source_url=url,
                            excerpt=excerpt,
                            filing_form=latest.form,
                            filing_date=latest.filing_date,
                            accession=latest.accession,
                            company=ticker,
                            label=f"{ticker} {latest.form} {change.change_type} {section_label}",
                            section=section_label,
                            result=result,
                        )
                        if not evidence:
                            continue
                        section_summaries.append(
                            (
                                f"{ticker} delta {section_label}",
                                f"[evidence:{evidence.evidence_id}]\n{clean_excerpt(excerpt, max_chars=1800)}",
                            )
                        )
                        is_1a = (change.item_code or "").upper() == "1A" or "1A" in section_label.upper()
                        if is_1a and task["id"] in {"risk_factor_changes", "executive_brief"}:
                            result.risk_deltas.append(
                                {
                                    "changeType": change.change_type,
                                    "heading": section_label,
                                    "excerpt": clean_excerpt(excerpt, max_chars=1400),
                                    "evidenceId": evidence.evidence_id,
                                    "url": url,
                                    "priorUrl": (
                                        archive_document_url(cik, prior.accession, prior.primary_document)
                                        if prior and prior.primary_document
                                        else None
                                    ),
                                    "cik": cik,
                                    "accession": latest.accession,
                                    "priorAccession": prior.accession if prior else None,
                                    "filingDate": latest.filing_date,
                                }
                            )

                result.filings.append(
                    {
                        "ticker": ticker,
                        "cik": cik,
                        "form": latest.form,
                        "filingDate": latest.filing_date,
                        "accession": latest.accession,
                        "url": url,
                        "priorAccession": prior.accession if prior else None,
                        "priorFilingDate": prior.filing_date if prior else None,
                        "priorUrl": (
                            archive_document_url(cik, prior.accession, prior.primary_document)
                            if prior and prior.primary_document
                            else None
                        ),
                    }
                )

            if task.get("needs_xbrl"):
                try:
                    facts = await self.edgar.companyfacts(cik)
                    entity_cik = pad_cik((facts.get("cik") if isinstance(facts, dict) else None) or cik)
                    if entity_cik != cik:
                        raise RuntimeError(f"companyfacts CIK {entity_cik} != requested {cik}")
                    normalized = self.edgar.normalize_companyfacts(facts)
                    for fact in normalized:
                        result.xbrl_facts.append({"ticker": ticker, "cik": cik, **fact})
                    result.kpi_rows.extend(
                        build_kpi_rows(
                            result.xbrl_facts,
                            ticker=ticker,
                            comparison_mode=comparison,
                        )
                    )
                except Exception as exc:
                    result.notes.append(f"{ticker}: company facts unavailable ({exc})")

            if task.get("needs_fr"):
                query = f'"{name}" OR {ticker} (securities OR disclosure OR export OR semiconductor OR automotive)'
                try:
                    fr = await self.fr.search(query, per_page=8)
                except Exception:
                    fr = {"count": 0, "results": [], "retrievedAt": _now(), "honestEmpty": True}
                if not fr.get("results"):
                    result.coverage["federalRegister"] = {
                        "status": "empty",
                        "query": query,
                        "retrievedAt": fr.get("retrievedAt") or _now(),
                        "ticker": ticker,
                        "cik": cik,
                    }
                    result.notes.append(f"{ticker}: no relevant Federal Register documents found.")
                for doc in fr.get("results") or []:
                    html_url = doc.get("htmlUrl") or doc.get("pdfUrl")
                    if not html_url:
                        continue
                    result.federal_register.append({"ticker": ticker, "cik": cik, **doc})
                    evidence = self._add_evidence(
                        result.evidence,
                        cik=cik,
                        source_type="federal_register",
                        source_url=html_url,
                        excerpt=(doc.get("abstract") or doc.get("title") or ""),
                        filing_form="FR",
                        filing_date=doc.get("publicationDate"),
                        document_number=doc.get("documentNumber"),
                        company=ticker,
                        label=doc.get("title") or "Federal Register document",
                        section=doc.get("title") or "Federal Register notice",
                        result=result,
                    )
                    if evidence:
                        fr_bits.append(
                            f"[evidence:{evidence.evidence_id}]\n{doc.get('title')}\n{doc.get('abstract') or ''}"
                        )

        # Final integrity gate before analysis.
        source_refs = [item.as_source_ref() for item in result.evidence.values()]
        assert_run_cik_matches_sources(run_ciks, source_refs)

        result.analyst_payload = map_reduce_sections(section_summaries, max_chars=10000) or (
            "Insufficient comparable filing sections were retrieved for the selected company and task."
        )
        if fr_bits:
            result.fr_payload = budget_context(fr_bits, max_chars=6000)
        else:
            result.fr_payload = ""
            if task.get("needs_fr") and "federalRegister" not in result.coverage:
                result.coverage["federalRegister"] = {
                    "status": "empty",
                    "retrievedAt": _now(),
                }
        return result
