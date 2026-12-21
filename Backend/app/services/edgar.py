"""SEC EDGAR client with fair-access throttling, retries, and disk cache."""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from app.config import Settings, get_settings
from app.security.ssrf import assert_url_allowed

SEC = "https://www.sec.gov"
DATA = "https://data.sec.gov"


MIN_INTERVAL_SEC = 0.125


@dataclass
class Filing:
    accession: str
    form: str
    filing_date: str
    primary_document: str | None = None
    company_name: str | None = None
    cik: str | None = None

    @property
    def archive_url(self) -> str | None:
        if not self.cik or not self.accession or not self.primary_document:
            return None
        acc = self.accession.replace("-", "")
        return f"{SEC}/Archives/edgar/data/{int(self.cik)}/{acc}/{self.primary_document}"


class EdgarClient:
    """Official SEC retrieval. Max ~8 req/s (125ms spacing), declared User-Agent."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._lock = asyncio.Lock()
        self._last = 0.0
        if not (self.settings.sec_user_agent or "").strip():
            raise ValueError("SEC_USER_AGENT is mandatory")
        self._cache_root = Path(self.settings.data_dir) / "cache" / "edgar"
        self._cache_root.mkdir(parents=True, exist_ok=True)

    def _headers(self) -> dict[str, str]:
        return {
            "User-Agent": self.settings.sec_user_agent,
            "Accept-Encoding": "gzip, deflate",
        }

    async def _throttle(self) -> None:
        async with self._lock:
            loop = asyncio.get_running_loop()
            now = loop.time()
            wait = max(0.0, MIN_INTERVAL_SEC - (now - self._last))
            if wait:
                await asyncio.sleep(wait)
            self._last = loop.time()

    def _cache_file(self, key: str) -> Path:
        safe = "".join(ch if ch.isalnum() or ch in "-_." else "_" for ch in key)[:180]
        return self._cache_root / f"{safe}.json"

    def _cache_get(self, key: str) -> Any | None:
        path = self._cache_file(key)
        if not path.exists():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return None

    def _cache_set(self, key: str, value: Any) -> None:
        path = self._cache_file(key)
        path.write_text(json.dumps(value), encoding="utf-8")

    @retry(
        retry=retry_if_exception_type((httpx.TimeoutException, httpx.NetworkError, httpx.HTTPStatusError)),
        wait=wait_exponential(multiplier=0.5, min=0.5, max=8),
        stop=stop_after_attempt(4),
        reraise=True,
    )
    async def _get_raw(self, url: str) -> httpx.Response:
        assert_url_allowed(url)
        await self._throttle()
        async with httpx.AsyncClient(timeout=45, headers=self._headers()) as client:
            response = await client.get(url)
            if response.status_code in {408, 429} or response.status_code >= 500:
                response.raise_for_status()
            response.raise_for_status()
            return response

    async def _get_json(self, url: str, *, cache_key: str | None = None) -> Any:
        if cache_key:
            cached = self._cache_get(cache_key)
            if cached is not None:
                return cached
        try:
            response = await self._get_raw(url)
            data = response.json()
            if cache_key:
                self._cache_set(cache_key, data)
            return data
        except Exception:
            if cache_key:
                cached = self._cache_get(cache_key)
                if cached is not None:
                    return cached
            raise

    async def _get_text(self, url: str, *, cache_key: str | None = None) -> str:
        if cache_key:
            path = self._cache_root / f"{cache_key}.txt"
            if path.exists():
                return path.read_text(encoding="utf-8", errors="ignore")
        try:
            response = await self._get_raw(url)
            text = response.text
            if cache_key:
                (self._cache_root / f"{cache_key}.txt").write_text(text, encoding="utf-8", errors="ignore")
            return text
        except Exception:
            if cache_key:
                path = self._cache_root / f"{cache_key}.txt"
                if path.exists():
                    return path.read_text(encoding="utf-8", errors="ignore")
            raise

    async def company_tickers_exchange(self) -> dict[str, Any]:
        return await self._get_json(
            f"{SEC}/files/company_tickers_exchange.json",
            cache_key="company_tickers_exchange",
        )

    async def submissions(self, cik: str) -> dict[str, Any]:
        padded = f"{int(cik):010d}"
        return await self._get_json(
            f"{DATA}/submissions/CIK{padded}.json",
            cache_key=f"submissions_{padded}",
        )

    async def companyfacts(self, cik: str) -> dict[str, Any]:
        padded = f"{int(cik):010d}"
        return await self._get_json(
            f"{DATA}/api/xbrl/companyfacts/CIK{padded}.json",
            cache_key=f"companyfacts_{padded}",
        )

    async def filing_list(
        self,
        cik: str,
        forms: set[str] | None = None,
        limit: int = 40,
        *,
        since: str | None = None,
    ) -> list[Filing]:
        data = await self.submissions(cik)
        name = data.get("name")
        recent = data.get("filings", {}).get("recent", {})
        accessions = recent.get("accessionNumber", []) or []
        form_list = recent.get("form", []) or []
        dates = recent.get("filingDate", []) or []
        docs = recent.get("primaryDocument", []) or []
        out: list[Filing] = []
        for accession, form, filing_date, primary in zip(accessions, form_list, dates, docs, strict=False):
            if forms and form not in forms:
                continue
            if since and str(filing_date) < since:
                continue
            out.append(
                Filing(
                    accession=str(accession),
                    form=str(form),
                    filing_date=str(filing_date),
                    primary_document=str(primary) if primary else None,
                    company_name=name,
                    cik=f"{int(cik):010d}",
                )
            )
            if len(out) >= limit:
                break
        return out

    async def download_html(self, cik: str, accession: str, primary_document: str) -> str:
        acc = accession.replace("-", "")
        url = f"{SEC}/Archives/edgar/data/{int(cik)}/{acc}/{primary_document}"
        return await self._get_text(url, cache_key=f"html_{int(cik)}_{acc}_{primary_document}")

    def normalize_companyfacts(self, facts: dict[str, Any]) -> list[dict[str, Any]]:
        """Flatten high-signal GAAP facts for KPI comparison and verification."""
        out: list[dict[str, Any]] = []
        us_gaap = ((facts.get("facts") or {}).get("us-gaap") or {})
        concepts = (
            "Revenue",
            "Revenues",
            "RevenueFromContractWithCustomerExcludingAssessedTax",
            "SalesRevenueNet",
            "NetIncomeLoss",
            "EarningsPerShareDiluted",
            "EarningsPerShareBasic",
            "CashAndCashEquivalentsAtCarryingValue",
            "Cash",
            "NetCashProvidedByUsedInOperatingActivities",
            "GrossProfit",
            "OperatingIncomeLoss",
            "Assets",
        )
        for concept in concepts:
            node = us_gaap.get(concept) or {}
            units = node.get("units") or {}
            for unit, series in units.items():
                if not isinstance(series, list):
                    continue
                for point in series[-40:]:
                    out.append(
                        {
                            "concept": concept,
                            "unit": unit,
                            "value": point.get("val"),
                            "fy": point.get("fy"),
                            "fp": point.get("fp"),
                            "start": point.get("start"),
                            "end": point.get("end"),
                            "form": point.get("form"),
                            "filed": point.get("filed"),
                            "accn": point.get("accn"),
                        }
                    )
        return out
