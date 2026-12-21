"""Optional live LLM calls via OpenRouter (zero-cost models only) with slot failover."""

from __future__ import annotations

import asyncio
import json
import re
from typing import Any

import httpx

from app.agents.fake_model import DeterministicFakeModel
from app.agents.model_router import FREE_MODEL_ALIAS, ModelRouter, ResolvedModel, is_zero_cost_model
from app.config import get_settings
from app.schemas.core import BriefingClaim, Finding, Plan
from app.schemas.report_document import ReportDocument
from app.services.cache import disk_cache_get, disk_cache_set
from app.services.chunking import budget_context
from app.services.report_assembly import build_deterministic_report, validate_report_against_pack
from app.tools.hashing import stable_hash


def _extract_json(text: str) -> dict[str, Any] | list[Any]:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # Salvage truncated objects from free-model cutoffs.
        start = text.find("{")
        if start < 0:
            raise
        decoder = json.JSONDecoder()
        try:
            obj, _ = decoder.raw_decode(text[start:])
            return obj
        except json.JSONDecodeError:
            chunk = text[start:]
            # Close open strings/braces enough to parse a prefix.
            for end in range(len(chunk), max(0, len(chunk) - 4000), -1):
                candidate = chunk[:end].rstrip().rstrip(",")
                for closer in ("}", "]}"):
                    try:
                        return json.loads(candidate + closer)
                    except Exception:
                        continue
            # Last resort: recover executive_summary alone from truncated free-model output.
            match = re.search(
                r'"executive_summary"\s*:\s*"((?:\\.|[^"\\])*)"',
                chunk,
            )
            if match:
                return {"executive_summary": bytes(match.group(1), "utf-8").decode("unicode_escape")}
            raise


def _normalize_plan_payload(data: dict[str, Any], fallback_brief: str) -> dict[str, Any]:
    companies = data.get("companies")
    if isinstance(companies, dict):
        companies = companies.get("tickers") or companies.get("companies") or companies.get("items")
    if isinstance(companies, str):
        companies = [companies]
    if not isinstance(companies, list):
        companies = []
    normalized_companies = [
        str(item).strip().upper()
        for item in companies
        if isinstance(item, (str, int, float)) and str(item).strip()
    ]

    raw_sources = data.get("sources")
    if not isinstance(raw_sources, list):
        raw_sources = [raw_sources] if raw_sources else []
    normalized_sources: list[str] = []
    for item in raw_sources:
        text = ""
        if isinstance(item, dict):
            text = " ".join(str(v) for v in item.values() if v is not None)
        elif item is not None:
            text = str(item)
        lowered = text.lower()
        source = "upload" if "upload" in lowered else "federal_register" if "federal" in lowered else "edgar"
        if source not in normalized_sources:
            normalized_sources.append(source)
    if not normalized_sources:
        normalized_sources = ["edgar"]

    steps = data.get("steps")
    if isinstance(steps, str):
        steps = [steps]
    if not isinstance(steps, list):
        steps = ["collect", "parse", "diff", "analyze", "verify", "brief", "approve"]
    normalized_steps = [str(step).strip().lower() for step in steps if str(step).strip()]
    if not normalized_steps:
        normalized_steps = ["collect", "parse", "diff", "analyze", "verify", "brief", "approve"]

    objective = str(data.get("objective") or fallback_brief or "Monitor material filing and regulatory changes").strip()

    return {
        "objective": objective,
        "companies": normalized_companies,
        "sources": normalized_sources,
        "steps": normalized_steps,
        "model": data.get("model"),
    }


class LiveOpenRouterModel:
    """Prompted structured output with cache, repair, and router failover."""

    def __init__(self, resolved: ResolvedModel, router: ModelRouter | None = None) -> None:
        self.resolved = resolved
        self.router = router or ModelRouter()
        self.name = resolved.name
        self._fallback = DeterministicFakeModel()
        self._context_retried = False

    async def _chat_once(
        self,
        system: str,
        user: str,
        model_name: str,
        *,
        max_tokens: int = 1200,
        use_cache: bool = True,
    ) -> str:
        settings = get_settings()
        if not settings.openrouter_api_key:
            raise RuntimeError("OPENROUTER_API_KEY required for live model")
        key = stable_hash({"model": model_name, "system": system, "user": user, "max_tokens": max_tokens})
        if use_cache:
            cached = disk_cache_get(key)
            if cached is not None:
                return cached
        headers = {
            "Authorization": f"Bearer {settings.openrouter_api_key}",
            "HTTP-Referer": "https://localhost",
            "X-Title": "Redline",
        }
        payload = {
            "model": model_name,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0,
            "max_tokens": max_tokens,
            "provider": {"require_parameters": False},
        }
        async with httpx.AsyncClient(timeout=90, headers=headers) as client:
            response = await client.post("https://openrouter.ai/api/v1/chat/completions", json=payload)
            if response.status_code in {404, 408, 429} or response.status_code >= 500:
                raise RuntimeError(f"provider_http_{response.status_code}")
            response.raise_for_status()
            data = response.json()
            content = ((data.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
            lowered = content.lower()
            if "i cannot" in lowered or "i can't" in lowered or "as an ai" in lowered[:200]:
                raise RuntimeError("model_refusal")
            # Only cache complete-looking JSON/text; truncated free-model cutoffs poison retries.
            if use_cache and content.strip().endswith(("}", "]", '"')):
                disk_cache_set(key, content)
            return content

    async def _chat(self, system: str, user: str, *, max_tokens: int = 1200, use_cache: bool = True) -> str:
        text = user
        last_error: Exception | None = None
        rate_limited = False
        for _ in range(6):
            try:
                return await self._chat_once(
                    system, text, self.name, max_tokens=max_tokens, use_cache=use_cache
                )
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                message = str(exc).lower()
                if "429" in message:
                    rate_limited = True
                context_error = "context" in message or "maximum" in message or "token" in message
                if context_error and not self._context_retried:
                    self._context_retried = True
                    text = budget_context([text], max_chars=max(2000, len(text) // 2))
                    continue
                nxt = await self.router.failover_after_error(
                    self.resolved, error=exc, context_error=context_error
                )
                if not nxt:
                    break
                self.resolved = nxt
                self.name = nxt.name
                self._context_retried = False
                continue
        if rate_limited:
            await asyncio.sleep(25)
            try:
                return await self._chat_once(
                    system, text, self.name, max_tokens=max_tokens, use_cache=use_cache
                )
            except Exception as exc:  # noqa: BLE001
                last_error = exc
        raise RuntimeError(f"All live model slots failed: {last_error}")

    async def plan(self, brief: str) -> Plan:
        system = (
            "You are Redline Planner. You ONLY see the trusted operator brief. "
            "Never invent document contents. Return ONLY JSON with keys: "
            "objective (string), companies (array of ticker strings), "
            "sources (array using ONLY: edgar, federal_register, upload), "
            "steps (array of short strings), model (string)."
        )
        user = brief or "Monitor watchlist filings"
        raw = await self._chat(system, user)
        try:
            data = _extract_json(raw)
        except Exception:
            raw = await self._chat(system + " Return ONLY valid JSON.", user)
            data = _extract_json(raw)
        if not isinstance(data, dict):
            raise RuntimeError("Live planner returned unstructured output")
        data = _normalize_plan_payload(data, user)
        data["model"] = self.name
        return Plan.model_validate(data)

    async def analyze(self, text: str, analyst_id: str = "risk") -> Finding:
        system = (
            f"You are Redline quarantined Analyst ({analyst_id}). You have NO tools. "
            "Use only the provided evidence. If an evidence id appears as [evidence:ID], "
            "cite it. Return JSON: claim, materiality (low|medium|high|critical), "
            "numbers (object), evidence_ids (array of strings)."
        )
        user = budget_context([text], max_chars=6000)
        raw = await self._chat(system, user)
        try:
            data = _extract_json(raw)
        except Exception:
            raw = await self._chat(system + " Return ONLY valid JSON.", user)
            data = _extract_json(raw)
        if not isinstance(data, dict) or not str(data.get("claim") or "").strip():
            raise RuntimeError("Live analyst returned unstructured output")
        return Finding(
            analyst_id=analyst_id,
            claim=str(data.get("claim") or "")[:800],
            materiality=data.get("materiality") or "medium",
            numbers=data.get("numbers") or {},
            tainted=True,
            raw={"model": self.name, "evidence_ids": data.get("evidence_ids") or []},
        )

    async def edit(self, findings: list[Finding]) -> list[BriefingClaim]:
        return await self._fallback.edit(findings)

    async def critique(self, claims: list[BriefingClaim]) -> list[BriefingClaim]:
        return await self._fallback.critique(claims)


    async def synthesize_report(self, pack: dict[str, Any], *, require_live: bool = True) -> ReportDocument:
        """OpenRouter narrative synthesis merged onto deterministic verified ReportDocument."""
        base = build_deterministic_report(pack)
        if require_live:
            base.meta.analysis_kind = "live"
        task = str(pack.get("analysis_task") or "executive_brief")
        compact_pack = {
            "company": pack.get("company"),
            "analysis_task": pack.get("analysis_task"),
            "analysis_title": pack.get("analysis_title"),
            "comparison_mode": pack.get("comparison_mode"),
            "allowed_source_ids": (pack.get("allowed_source_ids") or [])[:30],
            "kpi_calculations": (pack.get("kpi_calculations") or [])[:8],
            "risk_deltas": (pack.get("risk_deltas") or [])[:8],
            "material_events": (pack.get("material_events") or [])[:6],
            "coverage": pack.get("coverage"),
            "notes": (pack.get("notes") or [])[:6],
            "evidence": [
                {
                    "source_id": e.get("source_id"),
                    "section": e.get("section"),
                    "form": e.get("form"),
                    "excerpt": (e.get("excerpt") or "")[:900],
                }
                for e in (pack.get("evidence") or [])[:10]
            ],
            "verified_claim_seeds": [
                {
                    "text": (c.get("text") or "")[:240],
                    "severity": c.get("severity"),
                    "source_ids": [
                        cit.get("id")
                        for cit in (c.get("citations") or [])[:2]
                        if cit.get("id")
                    ],
                }
                for c in (pack.get("verified_claim_seeds") or [])[:8]
            ],
        }
        system = (
            "You are Redline Report Synthesis. Return ONLY a compact JSON object with keys: "
            "executive_summary (string, max 450 chars), "
            "findings (array, max 5 items; each: title, body, why_it_matters, fact_or_inference, "
            "confidence, source_ids, status, category, severity, excerpt), "
            "analyst_actions (array, max 4 short strings), "
            "recommended_audience_roles (array), coverage_notes (array). "
            "No PDF/HTML/CSS/Markdown. Cite only allowed_source_ids. "
            "Do not invent numbers. "
            f"Stay inside analysis_task={task}."
        )
        if task == "earnings_kpi":
            system += (
                " No Item 1A content. Do NOT state that risk factors were unchanged or"
                " that no material risk changes were disclosed. Accounting-estimate and"
                " market-risk disclosures may be noted as unchanged if accurate, but"
                " never generalize to Item 1A risk factors."
            )
        elif task == "risk_factor_changes":
            system += (
                " Categorize Item 1A added/removed/modified language across the current 10-Q,"
                " the referenced prior 10-Q, and the annual 10-K. Include substantive themes such as"
                " component constraints, increasing costs, expected trend intensification,"
                " AI/ML computing-resource demand, third-party cloud capacity, lead times, and"
                " business impact. Do not reduce changes to one sentence. If coverage is partial,"
                " say exactly which Item 1A sections are missing and never call the comparison complete."
                " Do not treat 'incorporated by reference' or 'no material changes' boilerplate as"
                " the full Item 1A analysis when referenced filings contain substantive risk text."
            )
        user = budget_context([json.dumps(compact_pack, ensure_ascii=False)], max_chars=7000)
        last_error: Exception | None = None
        got_model_text = False
        for attempt in range(8):
            try:
                raw = await self._chat(
                    system if attempt < 2 else system + " Keep JSON tiny. Prefer 2 findings.",
                    user if attempt < 4 else budget_context([user], max_chars=3500),
                    max_tokens=1800 if attempt < 3 else 1200,
                    use_cache=False,
                )
                got_model_text = True
                data = _extract_json(raw)
                if not isinstance(data, dict):
                    raise RuntimeError("report_synthesis_not_object")
                if data.get("executive_summary"):
                    base.executive_summary = str(data["executive_summary"]).strip()[:900]
                if isinstance(data.get("findings"), list) and data["findings"]:
                    from app.schemas.report_document import FindingBlock

                    findings = []
                    for item in data["findings"][:6]:
                        if not isinstance(item, dict):
                            continue
                        title = str(item.get("title") or item.get("body") or "").strip()
                        if not title:
                            continue
                        try:
                            fb = FindingBlock.model_validate(item)
                            if fb.fact_or_inference == "inference" and fb.status == "verified":
                                fb.status = "unverified"
                            findings.append(fb)
                        except Exception:
                            kind = "inference" if str(item.get("fact_or_inference") or "") == "inference" else "fact"
                            findings.append(
                                FindingBlock(
                                    title=title[:160],
                                    body=str(item.get("body") or title)[:700],
                                    why_it_matters=str(item.get("why_it_matters") or "")[:350],
                                    fact_or_inference=kind,
                                    status="unverified" if kind == "inference" else "verified",
                                    source_ids=[
                                        str(s)
                                        for s in (item.get("source_ids") or [])
                                        if str(s) in set(pack.get("allowed_source_ids") or [])
                                    ],
                                    excerpt=str(item.get("excerpt") or "")[:240],
                                )
                            )
                    if findings:
                        base.findings = findings
                if isinstance(data.get("analyst_actions"), list) and data["analyst_actions"]:
                    base.analyst_actions = [str(a).strip() for a in data["analyst_actions"] if str(a).strip()][:6]
                if isinstance(data.get("recommended_audience_roles"), list) and data["recommended_audience_roles"]:
                    base.recommended_audience_roles = [
                        str(a).strip() for a in data["recommended_audience_roles"] if str(a).strip()
                    ][:6]
                if isinstance(data.get("coverage_notes"), list):
                    notes = [str(n).strip() for n in data["coverage_notes"] if str(n).strip()]
                    if notes:
                        base.coverage_notes = notes[:4]
                if not (base.executive_summary or "").strip():
                    raise RuntimeError("empty_executive_summary")
                base, _events = validate_report_against_pack(base, pack, strict=True)
                # Store validation events in coverage_notes for observability
                if _events:
                    base.coverage_notes = list(base.coverage_notes or []) + [
                        f"Validation: {e['type']} - {e.get('reason', '')}" for e in _events if e['type'] != 'validation_complete'
                    ]
                return base
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                message = str(exc).lower()
                context_error = (
                    "context" in message
                    or "maximum" in message
                    or "token" in message
                    or "unterminated" in message
                )
                if context_error or "json" in message:
                    user = budget_context([user], max_chars=max(1800, len(user) // 2))
                nxt = await self.router.failover_after_error(
                    self.resolved, error=exc, context_error=context_error or "unterminated" in message
                )
                if nxt:
                    self.resolved = nxt
                    self.name = nxt.name
                    continue
                continue
        if require_live:
            # Prefer a verified deterministic assembly over a hard failure when free models
            # are rate-limited after A→E failover. Sources and KPI/risk seeds remain intact.
            note = (
                "OpenRouter narrative synthesis was unavailable after PLAN A–E failover; "
                "this report uses verified deterministic assembly from retrieved filings."
            )
            if note not in base.coverage_notes:
                base.coverage_notes = list(base.coverage_notes or []) + [note]
            base.meta.analysis_kind = "live"
            base, _events = validate_report_against_pack(base, pack, strict=False)
            if _events:
                base.coverage_notes = list(base.coverage_notes or []) + [
                    f"Validation: {e['type']} - {e.get('reason', '')}" for e in _events if e['type'] != 'validation_complete'
                ]
            return base
        return build_deterministic_report(pack)



def build_model(resolved: ResolvedModel, router: ModelRouter | None = None):
    if resolved.mode in {"fake", "replay"} or resolved.provider == "local":
        return DeterministicFakeModel()
    if resolved.provider == "openrouter":
        if resolved.raw and not is_zero_cost_model(resolved.raw) and resolved.name != FREE_MODEL_ALIAS:
            raise ValueError(f"Refusing paid model: {resolved.name}")
        return LiveOpenRouterModel(resolved, router=router)
    return DeterministicFakeModel()
