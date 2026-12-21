"""Federal Register retrieval with honest empty results."""

from __future__ import annotations

from typing import Any
from datetime import UTC, datetime

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from app.security.ssrf import assert_url_allowed

API = "https://www.federalregister.gov/api/v1"


class FederalRegisterClient:
    @retry(
        retry=retry_if_exception_type((httpx.TimeoutException, httpx.NetworkError, httpx.HTTPStatusError)),
        wait=wait_exponential(multiplier=0.4, min=0.4, max=6),
        stop=stop_after_attempt(3),
        reraise=True,
    )
    async def _get(self, url: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        assert_url_allowed(url)
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.get(url, params=params)
            if response.status_code in {408, 429} or response.status_code >= 500:
                response.raise_for_status()
            response.raise_for_status()
            return response.json()

    async def search(
        self,
        query: str,
        *,
        per_page: int = 20,
        agencies: list[str] | None = None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {
            "conditions[term]": query,
            "per_page": per_page,
            "order": "newest",
        }
        if agencies:
            for index, agency in enumerate(agencies[:5]):
                params[f"conditions[agencies][]"] = agency  # last wins for simple client; also add list below
            params["conditions[agencies][]"] = agencies[0]
        url = f"{API}/documents.json"
        try:
            data = await self._get(url, params)
        except Exception:
            return {
                "count": 0,
                "results": [],
                "error": "federal_register_unavailable",
                "retrievedAt": datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
            }
        results = data.get("results") or []
        count = int(data.get("count") or len(results))
        return {
            "count": count,
            "results": [self.normalize_document(item) for item in results],
            "items": [self.normalize_document(item) for item in results],
            "honestEmpty": count == 0 or len(results) == 0,
            "retrievedAt": datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        }

    async def document(self, document_number: str) -> dict[str, Any]:
        url = f"{API}/documents/{document_number}.json"
        raw = await self._get(url)
        return self.normalize_document(raw)

    def normalize_document(self, record: dict[str, Any]) -> dict[str, Any]:
        pdf = self.resolve_govinfo_pdf_url(record)
        return {
            "documentNumber": record.get("document_number"),
            "title": record.get("title") or "",
            "type": record.get("type") or record.get("subtype") or "",
            "publicationDate": record.get("publication_date"),
            "agencies": [a.get("name") for a in (record.get("agencies") or []) if isinstance(a, dict)],
            "htmlUrl": record.get("html_url"),
            "pdfUrl": pdf or record.get("pdf_url"),
            "abstract": (record.get("abstract") or "")[:1200],
            "excerpts": record.get("excerpts") or "",
        }

    def resolve_govinfo_pdf_url(self, record: dict[str, Any]) -> str | None:
        if record.get("pdf_url"):
            return record["pdf_url"]
        doc_no = record.get("document_number")
        pub = record.get("publication_date")
        if doc_no and pub:
            return f"https://www.govinfo.gov/content/pkg/FR-{pub}/pdf/{doc_no}.pdf"
        return None
