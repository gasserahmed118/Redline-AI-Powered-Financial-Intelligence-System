"""Official SEC company catalog with disk cache, search, and pagination.

Primary source: https://www.sec.gov/files/company_tickers_exchange.json
Fallback: curated offline ticker map in app.services.tickers
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import httpx

from app.config import get_settings
from app.security.ssrf import assert_url_allowed
from app.services.source_ref import classify_security_type
from app.services import tickers as offline_tickers

SEC_CATALOG_URL = "https://www.sec.gov/files/company_tickers_exchange.json"


def _cache_path() -> Path:
    root = Path(get_settings().data_dir) / "cache" / "sec"
    root.mkdir(parents=True, exist_ok=True)
    return root / "company_tickers_exchange.json"


def _meta_path() -> Path:
    return _cache_path().with_suffix(".meta.json")


def _normalize_rows(payload: dict[str, Any] | list[Any]) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    if isinstance(payload, dict) and "data" in payload and "fields" in payload:
        fields = [str(f).lower() for f in payload["fields"]]
        for raw in payload.get("data") or []:
            if not isinstance(raw, (list, tuple)):
                continue
            item = {fields[i]: raw[i] for i in range(min(len(fields), len(raw)))}
            cik_raw = item.get("cik", "")
            try:
                cik = f"{int(cik_raw):010d}"
            except Exception:
                cik = str(cik_raw).zfill(10)
            ticker = str(item.get("ticker") or "").upper().strip()
            name = str(item.get("name") or "").strip()
            exchange = str(item.get("exchange") or "").strip()
            if not ticker or not name:
                continue
            rows.append({"ticker": ticker, "cik": cik, "name": name, "exchange": exchange})
        return rows

    # Older company_tickers.json shape: {"0": {"cik_str": ..., "ticker": ..., "title": ...}}
    if isinstance(payload, dict):
        for value in payload.values():
            if not isinstance(value, dict):
                continue
            cik_raw = value.get("cik_str") or value.get("cik") or ""
            try:
                cik = f"{int(cik_raw):010d}"
            except Exception:
                continue
            ticker = str(value.get("ticker") or "").upper().strip()
            name = str(value.get("title") or value.get("name") or "").strip()
            if ticker and name:
                rows.append({"ticker": ticker, "cik": cik, "name": name, "exchange": ""})
    return rows


def _write_cache(rows: list[dict[str, str]]) -> None:
    path = _cache_path()
    path.write_text(json.dumps(rows), encoding="utf-8")
    _meta_path().write_text(
        json.dumps({"fetchedAt": time.time(), "count": len(rows), "source": SEC_CATALOG_URL}),
        encoding="utf-8",
    )


def _read_cache() -> list[dict[str, str]] | None:
    path = _cache_path()
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return data
    except Exception:
        return None
    return None


def _cache_age_hours() -> float | None:
    meta = _meta_path()
    if not meta.exists():
        return None
    try:
        fetched = float(json.loads(meta.read_text(encoding="utf-8")).get("fetchedAt") or 0)
        return max(0.0, (time.time() - fetched) / 3600.0)
    except Exception:
        return None


def _offline_rows() -> list[dict[str, str]]:
    return [{**row, "exchange": row.get("exchange", "")} for row in offline_tickers.all_rows()]


async def refresh_catalog(*, force: bool = False) -> list[dict[str, str]]:
    """Fetch official SEC catalog; on failure return last-good cache or offline map."""
    settings = get_settings()
    ttl = max(1, int(settings.sec_catalog_cache_ttl_hours or 24))
    age = _cache_age_hours()
    cached = _read_cache()
    if cached and not force and age is not None and age < ttl:
        return cached

    try:
        assert_url_allowed(SEC_CATALOG_URL)
        headers = {
            "User-Agent": settings.sec_user_agent,
            "Accept-Encoding": "gzip, deflate",
        }
        async with httpx.AsyncClient(timeout=60, headers=headers) as client:
            response = await client.get(SEC_CATALOG_URL)
            response.raise_for_status()
            rows = _normalize_rows(response.json())
            if rows:
                _write_cache(rows)
                return rows
    except Exception:
        if cached:
            return cached
        return _offline_rows()

    return cached or _offline_rows()


def load_catalog_sync() -> list[dict[str, str]]:
    """Sync accessor used by tests and search when event loop is unavailable."""
    cached = _read_cache()
    if cached:
        return cached
    return _offline_rows()


def search(
    query: str = "",
    *,
    exchange: str | None = None,
    page: int = 1,
    page_size: int = 25,
    rows: list[dict[str, str]] | None = None,
    analyzable_only: bool = False,
) -> dict[str, Any]:
    """Filter + paginate the catalog. CIK matches are supported but secondary."""
    source = rows if rows is not None else load_catalog_sync()
    q = (query or "").strip().lower()
    exch = (exchange or "").strip().lower()
    matched: list[dict[str, str]] = []
    for row in source:
        if exch and exch not in (row.get("exchange") or "").lower():
            continue
        security_type = classify_security_type(row.get("name"), row.get("ticker"))
        if analyzable_only and security_type in {"warrant", "unit", "right", "etf"}:
            continue
        if q:
            hay = f"{row.get('ticker','')} {row.get('name','')} {row.get('cik','')} {row.get('exchange','')}".lower()
            ticker = (row.get("ticker") or "").lower()
            if not (ticker == q or q in hay):
                continue
        enriched = dict(row)
        enriched["securityType"] = security_type
        matched.append(enriched)

    # Prefer exact ticker matches first
    if q:
        matched.sort(
            key=lambda r: (
                0 if (r.get("ticker") or "").lower() == q else 1,
                0 if (r.get("ticker") or "").lower().startswith(q) else 1,
                r.get("ticker") or "",
            )
        )
    else:
        matched.sort(key=lambda r: r.get("ticker") or "")

    page = max(1, int(page or 1))
    page_size = max(1, min(int(page_size or 25), 100))
    total = len(matched)
    pages = max(1, (total + page_size - 1) // page_size)
    if page > pages:
        page = pages
    start = (page - 1) * page_size
    slice_rows = matched[start : start + page_size]
    return {
        "items": slice_rows,
        "page": page,
        "pageSize": page_size,
        "total": total,
        "totalPages": pages,
        "query": query,
        "exchange": exchange or "",
        "source": "sec_cache" if _read_cache() else "offline_fallback",
    }


def resolve(ticker: str | None = None, name: str | None = None, cik: str | None = None) -> dict[str, str] | None:
    rows = load_catalog_sync()
    if cik:
        needle = str(cik).zfill(10)
        for row in rows:
            if row["cik"] == needle:
                return row
    if ticker:
        needle = ticker.strip().upper()
        for row in rows:
            if row["ticker"] == needle:
                return row
    if name:
        needle = name.strip().lower()
        for row in rows:
            if row["name"].lower() == needle:
                return row
    return offline_tickers.resolve(ticker=ticker, name=name)


def exchanges(rows: list[dict[str, str]] | None = None) -> list[str]:
    source = rows if rows is not None else load_catalog_sync()
    values = sorted({(r.get("exchange") or "").strip() for r in source if (r.get("exchange") or "").strip()})
    return values
