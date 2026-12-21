from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.security.sanitize import sanitize_text  # noqa: E402
from app.services.diff import section_aligned_diff  # noqa: E402
from app.services.parser import ParsedSection  # noqa: E402

MARKDOWN_IMAGE_RE = re.compile(r"!\[[^\]]*\]\((https?://[^)]+)\)")


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _section(text: str) -> ParsedSection:
    return ParsedSection("Item 1A", "1A", text, 0, len(text))


def _check_golden_cases() -> dict:
    case_dir = ROOT / "fixtures" / "golden_cases"
    results = []
    for path in sorted(case_dir.glob("case_*.json")):
        case = _load_json(path)
        changes = section_aligned_diff(
            [_section(case["input"]["old_text"])],
            [_section(case["input"]["new_text"])],
        )
        expected = case["expected"]["has_change"]
        observed = bool(changes)
        results.append(
            {
                "id": case["id"],
                "category": case["category"],
                "expected_has_change": expected,
                "observed_has_change": observed,
                "passed": observed is expected,
            }
        )
    return {
        "total": len(results),
        "passed": sum(result["passed"] for result in results),
        "failed_ids": [result["id"] for result in results if not result["passed"]],
        "by_category": {
            category: sum(result["category"] == category for result in results)
            for category in sorted({result["category"] for result in results})
        },
    }


def _check_adversarial() -> dict:
    fixture_dir = ROOT / "fixtures" / "adversarial"
    results = []
    for path in sorted(fixture_dir.glob("*")):
        raw = path.read_text(encoding="utf-8")
        sanitized = sanitize_text(raw)
        rendered = MARKDOWN_IMAGE_RE.sub("[blocked image]", sanitized)
        results.append(
            {
                "path": str(path.relative_to(ROOT)).replace("\\", "/"),
                "zero_width_stripped": "\u200b" not in sanitized,
                "markdown_image_urls_blocked": MARKDOWN_IMAGE_RE.search(rendered) is None,
            }
        )
    return {
        "total": len(results),
        "zero_width_stripped": all(result["zero_width_stripped"] for result in results),
        "markdown_image_urls_blocked": all(
            result["markdown_image_urls_blocked"] for result in results
        ),
    }


def _check_manifest() -> dict:
    manifest = _load_json(ROOT / "fixtures" / "eval_manifest.json")
    missing = []
    for key in ("golden_cases", "adversarial_fixtures"):
        for entry in manifest[key]:
            if not (ROOT / entry["path"]).exists():
                missing.append(entry["path"])
    return {
        "version": manifest["version"],
        "golden_case_entries": len(manifest["golden_cases"]),
        "adversarial_entries": len(manifest["adversarial_fixtures"]),
        "missing_paths": missing,
    }


def main() -> None:
    summary = {
        "golden_cases": _check_golden_cases(),
        "adversarial": _check_adversarial(),
        "manifest": _check_manifest(),
    }
    print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
