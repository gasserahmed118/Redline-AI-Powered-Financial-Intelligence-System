"""Single-agent baseline for comparison (same inputs, one call, no verification)."""

from __future__ import annotations

import json
from pathlib import Path

from app.agents.fake_model import DeterministicFakeModel
from app.services.diff import section_aligned_diff
from app.services.parser import ParsedSection
from app.security.sanitize import sanitize_text


async def run_baseline() -> dict:
    fixtures = Path(__file__).resolve().parents[1] / "fixtures" / "sample_sections"
    old = sanitize_text((fixtures / "old_10k_item_1a.txt").read_text(encoding="utf-8"), strip_tags=False)
    new = sanitize_text((fixtures / "new_10k_item_1a.txt").read_text(encoding="utf-8"), strip_tags=False)
    changes = section_aligned_diff(
        [ParsedSection("Item 1A", "1A", old, 0, len(old))],
        [ParsedSection("Item 1A", "1A", new, 0, len(new))],
    )
    model = DeterministicFakeModel()
    # One undifferentiated call — no parallel roles, no critic, no numeric states
    finding = await model.analyze(new if not changes else changes[0].diff, "mono")
    return {
        "mode": "single_agent_baseline",
        "llm_calls": 1,
        "claims": [finding.claim],
        "citations": 0,
        "numeric_states_attached": False,
        "critic_pass": False,
        "cost_usd": 0,
        "note": "Baseline intentionally omits verification and multi-agent structure.",
    }


if __name__ == "__main__":
    import asyncio

    print(json.dumps(asyncio.run(run_baseline()), indent=2))
