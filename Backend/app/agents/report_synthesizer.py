"""Report Synthesis agent — OpenRouter structured ReportDocument with validation/failover."""

from __future__ import annotations

from typing import Any

from app.agents.fake_model import DeterministicFakeModel
from app.schemas.report_document import ReportDocument
from app.services.report_assembly import build_deterministic_report, validate_report_against_pack


class ReportSynthesizer:
    def __init__(self, model: Any = None) -> None:
        self.model = model or DeterministicFakeModel()

    async def run(self, pack: dict[str, Any], *, require_live: bool = False) -> ReportDocument:
        if hasattr(self.model, "synthesize_report"):
            doc = await self.model.synthesize_report(pack, require_live=require_live)
        else:
            if require_live:
                raise RuntimeError("Live report synthesis requires an OpenRouter model")
            doc = build_deterministic_report(pack)
        if not isinstance(doc, ReportDocument):
            doc = ReportDocument.model_validate(doc)
        doc, _events = validate_report_against_pack(doc, pack)
        if _events:
            doc.coverage_notes = list(doc.coverage_notes or []) + [
                f"Validation: {e['type']} - {e.get('reason', '')}" for e in _events if e['type'] != 'validation_complete'
            ]
        return doc
