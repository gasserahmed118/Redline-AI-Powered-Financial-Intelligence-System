from dataclasses import dataclass
import difflib
import re


@dataclass
class SectionChange:
    item_code: str | None
    heading: str
    change_type: str
    before: str
    after: str
    ratio: float
    diff: str
    new_text: str = ""
    old_text: str = ""


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+", (text or "").strip())
    return [p.strip() for p in parts if p and p.strip()]


def readable_change_excerpt(
    *,
    change_type: str,
    old_text: str,
    new_text: str,
    max_chars: int = 1400,
) -> str:
    """Human-readable change summary — never emit unified-diff markers."""
    old_s = _sentences(old_text)
    new_s = _sentences(new_text)
    if change_type == "added":
        body = " ".join(new_s[:8]) or (new_text or "")[:max_chars]
        return f"Added language: {body}"[:max_chars]
    if change_type == "removed":
        body = " ".join(old_s[:8]) or (old_text or "")[:max_chars]
        return f"Removed language: {body}"[:max_chars]
    old_set = {s.lower() for s in old_s}
    new_set = {s.lower() for s in new_s}
    added = [s for s in new_s if s.lower() not in old_set][:6]
    removed = [s for s in old_s if s.lower() not in new_set][:4]
    bits: list[str] = []
    if added:
        bits.append("Added: " + " ".join(added))
    if removed:
        bits.append("Removed: " + " ".join(removed))
    if not bits:
        # Fall back to first differing lines without diff markup.
        matcher = difflib.SequenceMatcher(None, old_text.splitlines(), new_text.splitlines())
        for tag, i1, i2, j1, j2 in matcher.get_opcodes():
            if tag == "equal":
                continue
            if tag in {"insert", "replace"}:
                chunk = " ".join(new_text.splitlines()[j1:j2])[:400]
                if chunk:
                    bits.append(f"Updated: {chunk}")
                    break
            if tag in {"delete", "replace"}:
                chunk = " ".join(old_text.splitlines()[i1:i2])[:400]
                if chunk:
                    bits.append(f"Prior text: {chunk}")
                    break
    text = " | ".join(bits) if bits else "Risk factor language was rewritten versus the comparable filing."
    return text[:max_chars]


def section_aligned_diff(old_sections, new_sections) -> list[SectionChange]:
    old = {getattr(s, "item_code", None) or getattr(s, "heading", ""): s for s in old_sections}
    changes: list[SectionChange] = []
    for ns in new_sections:
        key = getattr(ns, "item_code", None) or getattr(ns, "heading", "")
        os = old.pop(key, None)
        if os is None:
            excerpt = readable_change_excerpt(change_type="added", old_text="", new_text=ns.text)
            changes.append(
                SectionChange(
                    key,
                    getattr(ns, "heading", ""),
                    "added",
                    "",
                    ns.text,
                    0.0,
                    excerpt,
                    new_text=ns.text,
                    old_text="",
                )
            )
            continue
        ratio = difflib.SequenceMatcher(None, os.text, ns.text).ratio()
        if ratio < 0.995:
            excerpt = readable_change_excerpt(change_type="modified", old_text=os.text, new_text=ns.text)
            changes.append(
                SectionChange(
                    key,
                    getattr(ns, "heading", ""),
                    "modified",
                    os.text,
                    ns.text,
                    ratio,
                    excerpt,
                    new_text=ns.text,
                    old_text=os.text,
                )
            )
    for key, os in old.items():
        excerpt = readable_change_excerpt(change_type="removed", old_text=os.text, new_text="")
        changes.append(
            SectionChange(
                key,
                getattr(os, "heading", ""),
                "removed",
                os.text,
                "",
                0.0,
                excerpt,
                new_text="",
                old_text=os.text,
            )
        )
    return changes
