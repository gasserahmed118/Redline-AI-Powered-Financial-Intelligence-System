"""Curated ticker/name -> CIK lookup for offline company selection.

The map is intentionally small and stable. It exists so the product UI can
resolve a ticker or company name without asking the user for a CIK. All
values are public SEC identifiers; no external API is called.
"""

from __future__ import annotations

from typing import Iterable

# ticker -> (CIK, official name)
_TICKERS: dict[str, tuple[str, str]] = {
    "AAPL": ("0000320193", "Apple Inc."),
    "MSFT": ("0000789019", "Microsoft Corporation"),
    "NVDA": ("0001045810", "NVIDIA Corporation"),
    "GOOGL": ("0001652044", "Alphabet Inc."),
    "AMZN": ("0001018724", "Amazon.com, Inc."),
    "META": ("0001326801", "Meta Platforms, Inc."),
    "TSLA": ("0001318605", "Tesla, Inc."),
    "NFLX": ("0001065280", "Netflix, Inc."),
    "AMD": ("0000002488", "Advanced Micro Devices, Inc."),
    "INTC": ("0000050863", "Intel Corporation"),
    "IBM": ("0000051143", "International Business Machines Corporation"),
    "CRM": ("0001108524", "Salesforce, Inc."),
    "ORCL": ("0001341439", "Oracle Corporation"),
    "ADBE": ("0000796343", "Adobe Inc."),
    "JPM": ("0000019617", "JPMorgan Chase & Co."),
    "BAC": ("0000070858", "Bank of America Corporation"),
    "WFC": ("0000072971", "Wells Fargo & Company"),
    "GS": ("0000886982", "The Goldman Sachs Group, Inc."),
    "V": ("0001403161", "Visa Inc."),
    "MA": ("0001141391", "Mastercard Incorporated"),
    "JNJ": ("0000200406", "Johnson & Johnson"),
    "PFE": ("0000078003", "Pfizer Inc."),
    "MRK": ("0000310158", "Merck & Co., Inc."),
    "XOM": ("0000034088", "Exxon Mobil Corporation"),
    "CVX": ("0000093410", "Chevron Corporation"),
    "T": ("0000732717", "AT&T Inc."),
    "VZ": ("0000732712", "Verizon Communications Inc."),
    "DIS": ("0001744489", "The Walt Disney Company"),
    "WMT": ("0000104169", "Walmart Inc."),
    "KO": ("0000021344", "The Coca-Cola Company"),
    "PEP": ("0000077476", "PepsiCo, Inc."),
    "NKE": ("0000320187", "NIKE, Inc."),
    "SBUX": ("0000829224", "Starbucks Corporation"),
    "COST": ("0000909832", "Costco Wholesale Corporation"),
    "PG": ("0000080424", "The Procter & Gamble Company"),
    "UNH": ("0000731766", "UnitedHealth Group Incorporated"),
    "HD": ("0000354950", "The Home Depot, Inc."),
    "MCD": ("0000063908", "McDonald's Corporation"),
}


def _rows() -> Iterable[dict[str, str]]:
    for ticker, (cik, name) in _TICKERS.items():
        yield {"ticker": ticker, "cik": cik, "name": name}


def search(query: str, limit: int = 8) -> list[dict[str, str]]:
    """Return companies whose ticker or name matches the query (case-insensitive)."""
    q = (query or "").strip().lower()
    if not q:
        return sorted(_rows(), key=lambda r: r["ticker"])[:limit]
    matches: list[tuple[int, dict[str, str]]] = []
    for row in _rows():
        ticker = row["ticker"].lower()
        name = row["name"].lower()
        score = 0
        if ticker == q:
            score = 4
        elif ticker.startswith(q):
            score = 3
        elif q in ticker:
            score = 2
        if name.startswith(q):
            score = max(score, 3)
        elif q in name:
            score = max(score, 1)
        if score > 0:
            matches.append((-score, row))
    matches.sort(key=lambda pair: (pair[0], pair[1]["ticker"]))
    return [row for _, row in matches[:limit]]


def resolve(ticker: str | None = None, name: str | None = None) -> dict[str, str] | None:
    """Best-effort resolve a company by ticker or exact name."""
    if ticker:
        row = _TICKERS.get(ticker.strip().upper())
        if row:
            cik, official = row
            return {"ticker": ticker.strip().upper(), "cik": cik, "name": official}
    if name:
        needle = name.strip().lower()
        for t, (cik, official) in _TICKERS.items():
            if official.lower() == needle:
                return {"ticker": t, "cik": cik, "name": official}
    return None


def all_rows() -> list[dict[str, str]]:
    return sorted(_rows(), key=lambda r: r["ticker"])
