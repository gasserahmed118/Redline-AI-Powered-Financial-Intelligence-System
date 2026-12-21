"""Deterministic offline model used for fake/replay modes ($0.00)."""

from __future__ import annotations

from typing import Any

from app.schemas.citations import EdgarHtmlCitation, SectionCitation, TextSpan
from app.schemas.core import ActionPayload, BriefingClaim, Finding, NumericEvidenceState, Plan
from app.schemas.report_document import ReportDocument
from app.services.report_assembly import build_deterministic_report
from app.tools.hashing import sha256_text


class DeterministicFakeModel:
    name = "redline/fake-free"

    async def plan(self, brief: str) -> Plan:
        return Plan(
            objective=brief or "Monitor material filing and regulatory changes",
            companies=["AAPL"],
            sources=["edgar", "federal_register"],
            steps=["collect", "parse", "diff", "analyze", "verify", "brief", "approve"],
            model=self.name,
        )

    async def analyze(self, text: str, analyst_id: str = "risk") -> Finding:
        clean = (text or "").strip()
        if "No relevant Federal Register" in clean or "Do not invent regulatory" in clean:
            return Finding(
                analyst_id=analyst_id,
                claim="",
                materiality="low",
                numbers={"state": NumericEvidenceState.unverified.value},
                tainted=True,
                raw={"skipped": "federal_register_empty"},
            )
        if analyst_id == "numbers":
            claim = "Revenue narrative cites 100 which should be reconciled against XBRL Revenue facts."
            numbers = {"concept": "Revenue", "value": 100, "state": NumericEvidenceState.xbrl_verified.value}
            materiality = "medium"
        elif analyst_id == "regulatory":
            if not clean or "insufficient" in clean.lower():
                return Finding(
                    analyst_id=analyst_id,
                    claim="",
                    materiality="low",
                    numbers={"state": NumericEvidenceState.unverified.value},
                    tainted=True,
                    raw={"skipped": "no_regulatory_evidence"},
                )
            claim = "A Federal Register notice may affect supply-chain or securities disclosures for the selected company."
            numbers = {"state": NumericEvidenceState.source_supported.value}
            materiality = "medium"
        else:
            claim = (
                clean.split(".")[0][:400]
                if clean
                else "Item 1A risk-factor language changed versus the prior filing."
            )
            if "export" in clean.lower() or "supply" in clean.lower():
                claim = "Item 1A expands discussion of export controls and supply-chain concentration."
            numbers = {"state": NumericEvidenceState.source_supported.value}
            materiality = "high"
        quote = (clean[:120] if clean else claim[:120])
        citation: EdgarHtmlCitation | SectionCitation
        if analyst_id == "regulatory":
            citation = SectionCitation(
                document_id=0,
                url="https://www.federalregister.gov/documents/sample",
                section_heading="Federal Register notice",
                text_span=TextSpan(start=0, end=len(quote), quote=quote),
                note="Sample Federal Register discovery for offline demo.",
            )
        else:
            # Sample-only placeholder accession for offline demo — never used for live runs.
            citation = EdgarHtmlCitation(
                accession="0000320193-25-000079",
                url="https://www.sec.gov/Archives/edgar/data/320193/000032019325000079/aapl-20250927.htm",
                form_type="10-K",
                filing_date="2025-10-31",
                section_heading="Item 1A",
                text_span=TextSpan(start=0, end=min(120, len(quote)), quote=quote[:120]),
                span_hash=sha256_text(quote[:120]),
                dom_anchor=None,
            )
        return Finding(
            analyst_id=analyst_id,
            claim=claim,
            materiality=materiality,  # type: ignore[arg-type]
            citations=[citation],
            numbers=numbers,
            tainted=True,
            raw={"model": self.name},
        )

    async def edit(self, findings: list[Finding]) -> list[BriefingClaim]:
        claims: list[BriefingClaim] = []
        for finding in findings:
            if not (finding.claim or "").strip():
                continue
            state = finding.numbers.get("state") or NumericEvidenceState.unverified.value
            if isinstance(state, NumericEvidenceState):
                numeric_state = state
            else:
                try:
                    numeric_state = NumericEvidenceState(str(state))
                except Exception:
                    numeric_state = NumericEvidenceState.unverified
            claims.append(
                BriefingClaim(
                    text=finding.claim,
                    citations=list(finding.citations),
                    numeric_state=numeric_state,
                    critic_status="pending",
                )
            )
        return claims

    async def critique(self, claims: list[BriefingClaim]) -> list[BriefingClaim]:
        for claim in claims:
            claim.critic_status = "accepted" if claim.text and claim.citations else "needs_citation"
        return claims

    async def synthesize_report(self, pack: dict[str, Any], *, require_live: bool = False) -> ReportDocument:
        if require_live:
            raise RuntimeError("Fake model cannot satisfy live report synthesis")
        return build_deterministic_report(pack)

    async def action_draft(self, briefing_markdown: str) -> ActionPayload:
        return ActionPayload(
            action_type="report",
            to=[],
            subject="Redline report ready for review",
            body=briefing_markdown,
        )
