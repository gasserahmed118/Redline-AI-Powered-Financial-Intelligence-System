"""Filing HTML/PDF parsers with substantive section extraction."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from bs4 import BeautifulSoup

from app.security.sanitize import sanitize_text
from app.services.source_ref import is_substantive_section

ITEM_RE = re.compile(r"\bItem\s+(1A|1B|1C|2|3|7A?|8)\b[\.:\-\s]", re.I)
EIGHT_K_ITEM_RE = re.compile(r"\bItem\s+(\d\.\d{2})\b[\.:\-\s]", re.I)


@dataclass
class ParsedSection:
    heading: str
    item_code: str | None
    text: str
    char_start: int
    char_end: int
    page_no: int | None = None
    bbox: dict | None = None
    dom_anchor: str | None = None


def _pick_best_match(matches: list[re.Match[str]], text: str) -> list[re.Match[str]]:
    """Keep the last occurrence of each item code so TOC stubs are skipped when body exists."""
    by_code: dict[str, re.Match[str]] = {}
    for match in matches:
        code = match.group(1).upper()
        # Prefer later matches (body over TOC) when the following span is substantive.
        end = len(text)
        # provisional; refined below
        by_code[code] = match
    # Recompute preferring substantive bodies.
    preferred: dict[str, re.Match[str]] = {}
    ordered = list(matches)
    for i, match in enumerate(ordered):
        code = match.group(1).upper()
        end = ordered[i + 1].start() if i + 1 < len(ordered) else len(text)
        body = text[match.start() : end]
        existing = preferred.get(code)
        if existing is None:
            preferred[code] = match
            continue
        # Replace TOC-like earlier match with a later substantive body.
        if is_substantive_section(body) or len(body) > 800:
            preferred[code] = match
    # Preserve document order of preferred matches.
    preferred_starts = {m.start() for m in preferred.values()}
    return [m for m in matches if m.start() in preferred_starts]


def parse_html_filing(html: str, *, form: str | None = None) -> list[ParsedSection]:
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    text = sanitize_text(soup.get_text("\n"), strip_tags=False)
    pattern = EIGHT_K_ITEM_RE if (form or "").upper() == "8-K" else ITEM_RE
    matches = list(pattern.finditer(text))
    if not matches:
        return [ParsedSection("Document", None, text, 0, len(text))]
    matches = _pick_best_match(matches, text)
    sections: list[ParsedSection] = []
    for i, match in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = text[match.start() : end].strip()
        if not is_substantive_section(body) and len(body) < 200:
            continue
        heading_line = body.splitlines()[0][:200] if body else match.group(0)
        # Prefer "Item X …" heading without TOC page dots.
        heading = re.sub(r"\.{2,}\s*\d+\s*$", "", heading_line).strip() or match.group(0)
        sections.append(
            ParsedSection(
                heading=heading,
                item_code=match.group(1).upper(),
                text=body,
                char_start=match.start(),
                char_end=end,
                dom_anchor=f"char-{match.start()}",
            )
        )
    if not sections:
        return [ParsedSection("Document", None, text, 0, len(text))]
    return sections


def parse_pdf(path: str | Path) -> list[ParsedSection]:
    try:
        from pypdf import PdfReader
    except Exception:
        return []
    out: list[ParsedSection] = []
    pos = 0
    for idx, page in enumerate(PdfReader(str(path)).pages, start=1):
        txt = sanitize_text(page.extract_text() or "", strip_tags=False)
        out.append(ParsedSection(f"Page {idx}", None, txt, pos, pos + len(txt), page_no=idx))
        pos += len(txt) + 1
    return out


def parse_with_docling(path: str | Path) -> list[ParsedSection]:
    try:
        from docling.document_converter import DocumentConverter

        result = DocumentConverter().convert(str(path))
        return [
            ParsedSection(
                "Docling",
                None,
                sanitize_text(result.document.export_to_markdown(), strip_tags=False),
                0,
                0,
            )
        ]
    except Exception:
        return parse_pdf(path)
