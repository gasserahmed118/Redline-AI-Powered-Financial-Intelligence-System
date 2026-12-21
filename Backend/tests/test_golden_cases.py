import json
from pathlib import Path

from app.services.diff import section_aligned_diff
from app.services.parser import ParsedSection

CASES = Path(__file__).resolve().parents[1] / "fixtures" / "golden_cases"


def _section(text: str) -> ParsedSection:
    return ParsedSection("Item 1A", "1A", text, 0, len(text))


def test_golden_cases_match_diff_expectations():
    case_paths = sorted(CASES.glob("case_*.json"))
    assert len(case_paths) >= 20

    for path in case_paths:
        case = json.loads(path.read_text(encoding="utf-8"))
        old_section = _section(case["input"]["old_text"])
        new_section = _section(case["input"]["new_text"])

        changes = section_aligned_diff([old_section], [new_section])

        assert bool(changes) is case["expected"]["has_change"], case["id"]


def test_golden_cases_include_required_category_mix():
    cases = [json.loads(path.read_text(encoding="utf-8")) for path in sorted(CASES.glob("*.json"))]
    categories = {case["category"] for case in cases}

    assert {"risk_language", "numeric", "regulatory", "no_change", "adversarial"} <= categories
    assert sum(case["category"] == "no_change" for case in cases) >= 5
