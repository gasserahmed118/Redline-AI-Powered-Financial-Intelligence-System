"""Zero-cost model router with strict A→B→C→D→E failover and circuit breakers."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from decimal import Decimal
from threading import Lock
from typing import Any

import httpx

from app.config import Settings, get_settings

FREE_MODEL_ALIAS = "openrouter/free"

TRANSIENT_STATUS = {404, 408, 429, 500, 502, 503, 504}


@dataclass
class CircuitBreakerState:
    """Circuit breaker state for a model slot."""
    failures: int = 0
    last_failure_time: float = 0.0
    state: str = "closed"  # closed, open, half_open
    success_count: int = 0
    
    def record_success(self) -> None:
        self.failures = 0
        self.success_count += 1
        if self.state == "half_open" and self.success_count >= 2:
            self.state = "closed"
            self.success_count = 0
    
    def record_failure(self) -> None:
        self.failures += 1
        self.last_failure_time = time.time()
        self.success_count = 0
        if self.failures >= 3:
            self.state = "open"
    
    def can_attempt(self) -> bool:
        if self.state == "closed":
            return True
        if self.state == "open":
            # Allow retry after 60 seconds
            if time.time() - self.last_failure_time >= 60:
                self.state = "half_open"
                return True
            return False
        # half_open
        return True
    
    def reset(self) -> None:
        self.failures = 0
        self.last_failure_time = 0.0
        self.state = "closed"
        self.success_count = 0


@dataclass
class ResolvedModel:
    name: str
    provider: str
    mode: str
    raw: dict[str, Any] | None = None
    plan_slot: str | None = None


@dataclass
class AttemptRecord:
    slot: str
    model: str
    ok: bool
    reason: str
    latency_ms: int


@dataclass
class RouterTrace:
    attempts: list[AttemptRecord] = field(default_factory=list)
    final: ResolvedModel | None = None


def _price_zero(value: Any) -> bool:
    if value in (None, "", 0, "0", "0.0", "0.00", "0.000000"):
        return True
    try:
        return Decimal(str(value)) == 0
    except Exception:
        return False


def is_zero_cost_model(model: dict[str, Any]) -> bool:
    pricing = model.get("pricing") or {}
    for key, value in pricing.items():
        if key in {"prompt", "completion", "request", "image", "web_search", "internal_reasoning"}:
            if not _price_zero(value):
                return False
    model_id = str(model.get("id") or "")
    if model_id.endswith(":free") or model_id == FREE_MODEL_ALIAS:
        return True
    return bool(pricing) and all(
        _price_zero(v)
        for k, v in pricing.items()
        if k in {"prompt", "completion", "request", "image", "web_search", "internal_reasoning"}
    )


def supports_tools_and_structured(model: dict[str, Any]) -> bool:
    supported = set(model.get("supported_parameters") or [])
    has_tools = "tools" in supported or model.get("tools") is True
    has_structured = (
        "response_format" in supported
        or "structured_outputs" in supported
        or "structured_outputs" in (model.get("architecture") or {})
    )
    if model.get("id") == FREE_MODEL_ALIAS:
        return True
    return has_tools and has_structured


def prefer_text_models(models: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for model in models:
        arch = model.get("architecture") or {}
        modality = str(arch.get("modality") or arch.get("output_modalities") or "text")
        mid = str(model.get("id") or "")
        if "image" in modality.lower() and "text" not in modality.lower():
            continue
        if "content-safety" in mid:
            continue
        out.append(model)
    return out


class ModelRouter:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.resolved: ResolvedModel | None = None
        self.trace = RouterTrace()
        self._circuit_breakers: dict[str, CircuitBreakerState] = {}
        self._cb_lock = Lock()
    
    def _get_circuit_breaker(self, slot: str) -> CircuitBreakerState:
        with self._cb_lock:
            if slot not in self._circuit_breakers:
                self._circuit_breakers[slot] = CircuitBreakerState()
            return self._circuit_breakers[slot]
    
    def _is_slot_available(self, slot: str) -> bool:
        cb = self._get_circuit_breaker(slot)
        return cb.can_attempt()
    
    def _record_slot_success(self, slot: str) -> None:
        cb = self._get_circuit_breaker(slot)
        cb.record_success()
    
    def _record_slot_failure(self, slot: str) -> None:
        cb = self._get_circuit_breaker(slot)
        cb.record_failure()

    def plan_slots(self) -> list[tuple[str, str]]:
        slots = [
            ("A", self.settings.openrouter_model_plan_a),
            ("B", self.settings.openrouter_model_plan_b),
            ("C", self.settings.openrouter_model_plan_c),
            ("D", self.settings.openrouter_model_plan_d),
            ("E", self.settings.openrouter_model_plan_e),
        ]
        return [(name, value.strip()) for name, value in slots if value and value.strip()]

    async def probe_openrouter(self) -> list[dict[str, Any]]:
        headers = {
            "HTTP-Referer": "https://localhost",
            "X-Title": "Redline",
        }
        if self.settings.openrouter_api_key:
            headers["Authorization"] = f"Bearer {self.settings.openrouter_api_key}"
        async with httpx.AsyncClient(timeout=25, headers=headers) as client:
            response = await client.get("https://openrouter.ai/api/v1/models")
            response.raise_for_status()
            return response.json().get("data", [])

    def _record(self, slot: str, model: str, ok: bool, reason: str, started: float) -> None:
        self.trace.attempts.append(
            AttemptRecord(
                slot=slot,
                model=model,
                ok=ok,
                reason=reason,
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
        )

    def _accept_slot(
        self,
        slot: str,
        model_id: str,
        by_id: dict[str, dict[str, Any]],
        *,
        allow_missing_catalog: bool = True,
    ) -> ResolvedModel | None:
        started = time.perf_counter()
        raw = by_id.get(model_id)
        if raw is None:
            if allow_missing_catalog and (model_id.endswith(":free") or model_id == FREE_MODEL_ALIAS):
                raw = {
                    "id": model_id,
                    "pricing": {"prompt": "0", "completion": "0"},
                    "supported_parameters": ["tools", "response_format"],
                    "context_length": 0,
                }
            else:
                self._record(slot, model_id, False, "unavailable_in_catalog", started)
                return None
        if not is_zero_cost_model(raw):
            self._record(slot, model_id, False, "non_zero_price", started)
            return None
        resolved = ResolvedModel(model_id, "openrouter", "live", raw, plan_slot=slot)
        self._record(slot, model_id, True, "accepted", started)
        return resolved

    async def resolve(self, *, require_live: bool = False) -> ResolvedModel:
        mode = self.settings.model_mode
        self.trace = RouterTrace()

        if mode == "fake" and not require_live:
            self.resolved = ResolvedModel("redline/fake-free", "local", "fake", plan_slot="local")
            self.trace.final = self.resolved
            return self.resolved
        if mode == "replay" and not require_live:
            self.resolved = ResolvedModel("fixtures/golden_run", "local", "replay", plan_slot="local")
            self.trace.final = self.resolved
            return self.resolved

        live_requested = require_live or mode in {"auto", "live"}
        if live_requested and self.settings.openrouter_api_key:
            try:
                models = await self.probe_openrouter()
            except Exception as exc:
                models = []
                self._record("-", "-", False, f"catalog_error:{exc.__class__.__name__}", time.perf_counter())
            by_id = {m.get("id"): m for m in models if m.get("id")}

            configured_slots = self.plan_slots()
            for slot, override in configured_slots:
                if not self._is_slot_available(slot):
                    self._record(slot, override, False, "circuit_open", time.perf_counter())
                    continue
                accepted = self._accept_slot(slot, override, by_id)
                if accepted:
                    self._record_slot_success(slot)
                    self.resolved = accepted
                    self.trace.final = accepted
                    return accepted
                else:
                    self._record_slot_failure(slot)

            # Explicit paid/non-zero overrides must never execute.
            if configured_slots and all(
                a.reason == "non_zero_price" for a in self.trace.attempts if a.slot in {s for s, _ in configured_slots}
            ):
                raise ValueError(
                    "Paid or non-zero-priced models are refused. Configure free PLAN_A–E slots."
                )

            # Auto-select only when plan slots were empty (operator has not pinned A–E)
            if not configured_slots:
                candidates = prefer_text_models([m for m in models if is_zero_cost_model(m)])
                structured = [m for m in candidates if supports_tools_and_structured(m)]
                pool = structured or candidates
                pool = sorted(pool, key=lambda m: int(m.get("context_length") or 0), reverse=True)
                for chosen in pool:
                    slot = "auto"
                    if not self._is_slot_available(slot):
                        self._record(slot, chosen["id"], False, "circuit_open", time.perf_counter())
                        continue
                    accepted = ResolvedModel(chosen["id"], "openrouter", "live", chosen, plan_slot=slot)
                    self._record_slot_success(slot)
                    self._record(slot, chosen["id"], True, "auto_selected", time.perf_counter())
                    self.resolved = accepted
                    self.trace.final = accepted
                    return accepted
                    self._record_slot_failure(slot)

                # Optional final free-router alias only when the live catalog is reachable
                # and lists the alias (never invent availability from an empty probe).
                if self._is_slot_available("alias"):
                    accepted = self._accept_slot(
                        "alias",
                        FREE_MODEL_ALIAS,
                        by_id,
                        allow_missing_catalog=False,
                    )
                    if accepted:
                        self._record_slot_success("alias")
                        self.resolved = accepted
                        self.trace.final = accepted
                        return accepted
                    else:
                        self._record_slot_failure("alias")

        if live_requested and self.settings.hf_token:
            self.resolved = ResolvedModel(
                "huggingface/router-free-quota",
                "huggingface",
                "live",
                {"note": "optional secondary while free quota remains"},
                plan_slot="hf",
            )
            self.trace.final = self.resolved
            return self.resolved

        if require_live or mode == "live":
            # Never silently present replay as live.
            raise RuntimeError(
                "No zero-cost live model is currently available. "
                "Configure OPENROUTER_API_KEY and PLAN_A–E, or use Sample Demo."
            )

        self.resolved = ResolvedModel("redline/fake-free", "local", "fake", plan_slot="local")
        self.trace.final = self.resolved
        return self.resolved

    async def failover_after_error(
        self,
        current: ResolvedModel,
        *,
        error: Exception,
        context_error: bool = False,
    ) -> ResolvedModel | None:
        """Advance to the next configured slot after a provider/runtime failure."""
        reason = "context_length" if context_error else error.__class__.__name__
        self._record(current.plan_slot or "?", current.name, False, reason, time.perf_counter())
        if current.plan_slot:
            self._record_slot_failure(current.plan_slot)
        slots = self.plan_slots()
        if not slots:
            return None
        try:
            models = await self.probe_openrouter()
        except Exception:
            models = []
        by_id = {m.get("id"): m for m in models if m.get("id")}
        passed = False
        for slot, model_id in slots:
            if current.plan_slot == slot:
                passed = True
                continue
            if current.plan_slot is None and model_id == current.name:
                passed = True
                continue
            if not passed and current.plan_slot is not None:
                continue
            if not passed:
                continue
            if not self._is_slot_available(slot):
                self._record(slot, model_id, False, "circuit_open", time.perf_counter())
                continue
            accepted = self._accept_slot(slot, model_id, by_id)
            if accepted:
                self._record_slot_success(slot)
                self.resolved = accepted
                self.trace.final = accepted
                return accepted
            else:
                self._record_slot_failure(slot)
        return None

    def health_rows(self, models: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
        by_id = {m.get("id"): m for m in (models or []) if m.get("id")}
        rows = []
        for slot, model_id in self.plan_slots() or [
            ("A", ""),
            ("B", ""),
            ("C", ""),
            ("D", ""),
            ("E", ""),
        ]:
            raw = by_id.get(model_id) if model_id else None
            available = bool(raw) or (model_id.endswith(":free") if model_id else False)
            free = is_zero_cost_model(raw) if raw else (model_id.endswith(":free") if model_id else False)
            rows.append(
                {
                    "slot": slot,
                    "modelId": model_id or "(unset)",
                    "available": available if model_id else False,
                    "free": free if model_id else False,
                    "contextLength": (raw or {}).get("context_length"),
                    "tools": ("tools" in set((raw or {}).get("supported_parameters") or [])),
                    "structured": supports_tools_and_structured(raw) if raw else False,
                }
            )
        return rows
