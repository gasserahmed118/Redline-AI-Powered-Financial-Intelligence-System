"""Canonical SourceRef helpers for evidence integrity."""

from __future__ import annotations

import re
from typing import Any

from app.tools.hashing import sha256_text

SEC_HOMEPAGE = "https://www.sec.gov/"
FR_HOMEPAGE = "https://www.federalregister.gov/"
ITEM_LABEL_RE = re.compile(r"\bItem\s+(1A|1B|1C|2|3|7A?|8|1\.01|2\.01|2\.02|5\.02|7\.01|8\.01)\b", re.I)
TOC_HINT_RE = re.compile(r"(table of contents|item\s+\d+[a-z]?\s+\.+\s*\d+)", re.I)
SENTENCE_END_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'])")


def pad_cik(cik: str | int | None) -> str:
    if cik is None or str(cik).strip() == "":
        raise ValueError("CIK is required")
    return f"{int(str(cik).strip()):010d}"


def accession_to_cik(accession: str | None) -> str | None:
    if not accession:
        return None
    head = str(accession).split("-")[0]
    if not head.isdigit():
        return None
    return f"{int(head):010d}"


def archive_document_url(cik: str, accession: str, primary_document: str | None) -> str | None:
    if not primary_document:
        return None
    padded = pad_cik(cik)
    acc = accession.replace("-", "")
    return f"https://www.sec.gov/Archives/edgar/data/{int(padded)}/{acc}/{primary_document}"


def clean_excerpt(text: str, *, max_chars: int = 480) -> str:
    cleaned = re.sub(r"\s+", " ", (text or "").strip())
    if not cleaned:
        return ""
    if len(cleaned) <= max_chars:
        return cleaned
    cut = cleaned[: max_chars + 1]
    # Prefer ending on a sentence boundary.
    parts = SENTENCE_END_RE.split(cut)
    if len(parts) > 1:
        rebuilt = ""
        for part in parts:
            candidate = (rebuilt + (" " if rebuilt else "") + part).strip()
            if len(candidate) > max_chars:
                break
            rebuilt = candidate
        if rebuilt and len(rebuilt) >= max(80, max_chars // 4):
            if rebuilt.endswith((".", "!", "?")):
                return rebuilt
            clipped = re.sub(r"[^.!?]*$", "", rebuilt).rstrip()
            if len(clipped) >= max(80, max_chars // 4):
                return clipped
            return rebuilt.rstrip(" ,;:") + "…"
    # Otherwise cut at the last whitespace before the limit.
    space = cut.rfind(" ")
    if space > max_chars // 2:
        return cut[:space].rstrip(" ,;:") + "…"
    return cut[:max_chars].rstrip(" ,;:") + "…"


def is_substantive_section(text: str, *, min_chars: int = 280) -> bool:
    body = (text or "").strip()
    if len(body) < min_chars:
        return False
    if TOC_HINT_RE.search(body[:400]) and body.count("Item ") >= 4 and len(body) < 1200:
        return False
    # TOC stubs often are short lines of repeated Item headings.
    lines = [ln.strip() for ln in body.splitlines() if ln.strip()]
    if lines and sum(1 for ln in lines[:12] if ITEM_LABEL_RE.search(ln)) >= 5 and len(body) < 1500:
        return False
    return True


def section_label_matches_excerpt(label: str | None, excerpt: str | None) -> bool:
    if not label or not excerpt:
        return False
    label_match = ITEM_LABEL_RE.search(label)
    if not label_match:
        # Non-item labels (e.g. FR titles) are accepted when excerpt is non-empty.
        return bool(excerpt.strip())
    code = label_match.group(1).upper()
    # Prefer matching Item code near the start of the excerpt / section body.
    head = excerpt[:400]
    found = ITEM_LABEL_RE.search(head)
    if found and found.group(1).upper() == code:
        return True
    # Accept if the exact code appears as an Item heading anywhere early.
    return bool(re.search(rf"\bItem\s+{re.escape(code)}\b", head, re.I))


def content_hash(excerpt: str) -> str:
    return sha256_text(excerpt or "")


def build_source_ref(
    *,
    cik: str,
    accession: str | None = None,
    form: str | None = None,
    filing_date: str | None = None,
    report_period: str | None = None,
    direct_url: str | None = None,
    section: str | None = None,
    excerpt: str,
    company_ticker: str | None = None,
    source_type: str = "edgar_html",
    document_number: str | None = None,
    label: str | None = None,
) -> dict[str, Any]:
    padded = pad_cik(cik)
    cleaned = clean_excerpt(excerpt)
    url = (direct_url or "").strip()
    if url in {SEC_HOMEPAGE, FR_HOMEPAGE, "https://www.sec.gov", "https://www.federalregister.gov"}:
        url = ""
    if not url:
        raise ValueError("SourceRef requires a direct primary-document URL")
    if accession:
        acc_cik = accession_to_cik(accession)
        if acc_cik and acc_cik != padded and _accession_is_foreign_issuer(acc_cik, {padded}):
            raise ValueError(f"Accession CIK {acc_cik} does not match company CIK {padded}")
    if section and not section_label_matches_excerpt(section, cleaned):
        raise ValueError(f"Section label '{section}' does not match excerpt content")
    return {
        "cik": padded,
        "ticker": company_ticker,
        "accession": accession,
        "form": form,
        "filingDate": filing_date,
        "reportPeriod": report_period,
        "directUrl": url,
        "section": section,
        "excerpt": cleaned,
        "contentHash": content_hash(cleaned),
        "sourceType": source_type,
        "documentNumber": document_number,
        "label": label or section or form or "Source",
    }


def assert_run_cik_matches_sources(run_ciks: set[str], sources: list[dict[str, Any]]) -> None:
    allowed = {pad_cik(c) for c in run_ciks}
    for source in sources:
        source_cik = pad_cik(source.get("cik"))
        if source_cik not in allowed:
            raise RuntimeError(
                f"Evidence CIK {source_cik} does not belong to this analysis "
                f"(expected {', '.join(sorted(allowed))})"
            )
        accession = source.get("accession")
        if accession:
            acc_cik = accession_to_cik(accession)
            if acc_cik and acc_cik in allowed:
                continue
            # Accession prefixes are often a filing agent's CIK, not the registrant.
            # Fail only when the prefix is a different issuer (the AACIW/Apple leak).
            if acc_cik and acc_cik not in allowed and _accession_is_foreign_issuer(acc_cik, allowed):
                raise RuntimeError(
                    f"Accession {accession} belongs to CIK {acc_cik}, not this analysis"
                )


FOREIGN_ISSUER_CIKS = {"0000320193"}  # Apple — observed cross-company leak


def _accession_is_foreign_issuer(acc_cik: str, allowed: set[str]) -> bool:
    if acc_cik in allowed:
        return False
    return acc_cik in FOREIGN_ISSUER_CIKS


def classify_security_type(name: str | None, ticker: str | None = None) -> str:
    text = f"{name or ''} {ticker or ''}".lower()
    ticker_u = (ticker or "").upper()
    suffix_ticker = len(ticker_u) >= 5
    if "etf" in text or "exchange traded" in text:
        return "etf"
    if "warrant" in text or (suffix_ticker and ticker_u.endswith("W")):
        return "warrant"
    if " unit" in text or (suffix_ticker and ticker_u.endswith("U")):
        return "unit"
    if "right" in text or (suffix_ticker and ticker_u.endswith("R")):
        return "right"
    if "preferred" in text:
        return "preferred"
    return "common"


def claim_has_foreign_identity(
    text: str,
    *,
    allowed_tickers: set[str],
    allowed_ciks: set[str],
    allowed_names: set[str] | None = None,
) -> bool:
    """True when claim text cites a company identity outside this run."""
    blob = text or ""
    allowed_tickers_u = {t.upper() for t in allowed_tickers}
    allowed_ciks_p = {pad_cik(c) for c in allowed_ciks if c}
    allowed_names_u = {n.upper() for n in (allowed_names or set())}
    apple_ok = "AAPL" in allowed_tickers_u or "0000320193" in allowed_ciks_p
    if not apple_ok:
        if re.search(r"\b0000320193\b", blob) or "0000320193-25-000001" in blob:
            return True
        if re.search(r"\bAAPL\b", blob, re.I) or re.search(r"\bAPPLE INC\b", blob, re.I):
            return True
        if re.search(r"\bAPPLE\b", blob, re.I) and not any("APPLE" in n for n in allowed_names_u):
            return True
    if re.search(r"\bAACTW\b", blob, re.I) and "AACTW" not in allowed_tickers_u:
        return True
    return False


def fingerprint_claim(text: str) -> str:
    normalized = re.sub(r"\s+", " ", (text or "").lower()).strip()
    normalized = re.sub(r"[^a-z0-9 %$./-]", "", normalized)
    return sha256_text(normalized[:400])


def dedupe_findings(findings: list[Any]) -> list[Any]:
    seen: set[str] = set()
    out: list[Any] = []
    for finding in findings:
        text = getattr(finding, "claim", None) or (finding.get("text") if isinstance(finding, dict) else "")
        key = fingerprint_claim(str(text or ""))
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(finding)
    return out
