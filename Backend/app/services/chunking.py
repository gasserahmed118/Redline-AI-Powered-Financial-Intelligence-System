"""Chunking and context budgeting for large filings."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class TextChunk:
    chunk_id: str
    text: str
    char_start: int
    char_end: int
    heading: str | None = None


def chunk_text(
    text: str,
    *,
    chunk_size: int = 3500,
    overlap: int = 250,
    heading: str | None = None,
    prefix: str = "chunk",
) -> list[TextChunk]:
    body = text or ""
    if not body.strip():
        return []
    chunk_size = max(500, chunk_size)
    overlap = max(0, min(overlap, chunk_size // 3))
    chunks: list[TextChunk] = []
    start = 0
    index = 0
    while start < len(body):
        end = min(len(body), start + chunk_size)
        # Prefer break on paragraph boundary
        if end < len(body):
            break_at = body.rfind("\n\n", start + chunk_size // 2, end)
            if break_at > start:
                end = break_at
        piece = body[start:end].strip()
        if piece:
            chunks.append(
                TextChunk(
                    chunk_id=f"{prefix}-{index}",
                    text=piece,
                    char_start=start,
                    char_end=end,
                    heading=heading,
                )
            )
            index += 1
        if end >= len(body):
            break
        start = max(end - overlap, start + 1)
    return chunks


def budget_context(parts: list[str], *, max_chars: int = 12000) -> str:
    """Concatenate parts under a hard character budget."""
    out: list[str] = []
    used = 0
    for part in parts:
        text = (part or "").strip()
        if not text:
            continue
        if used + len(text) + 2 > max_chars:
            remaining = max_chars - used - 20
            if remaining > 200:
                out.append(text[:remaining] + "\n…[truncated]")
            break
        out.append(text)
        used += len(text) + 2
    return "\n\n".join(out)


def map_reduce_sections(sections: list[tuple[str, str]], *, max_chars: int = 10000) -> str:
    """Cheap deterministic map-reduce: keep heading + truncated body per section."""
    mapped: list[str] = []
    per = max(800, max_chars // max(1, len(sections)))
    for heading, body in sections:
        excerpt = (body or "").strip()
        if len(excerpt) > per:
            excerpt = excerpt[:per] + "\n…[truncated]"
        mapped.append(f"## {heading}\n{excerpt}")
    return budget_context(mapped, max_chars=max_chars)
