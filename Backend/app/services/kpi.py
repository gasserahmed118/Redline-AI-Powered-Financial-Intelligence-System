"""XBRL KPI comparison helpers — equal duration, comparable fiscal context."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

KPI_CONCEPTS: list[tuple[str, tuple[str, ...]]] = [
    ("Revenue", ("RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet", "Revenues", "Revenue")),
    ("Net income", ("NetIncomeLoss",)),
    ("EPS (diluted)", ("EarningsPerShareDiluted", "EarningsPerShareBasic")),
    ("Cash", ("CashAndCashEquivalentsAtCarryingValue", "Cash")),
    ("Operating cash flow", ("NetCashProvidedByUsedInOperatingActivities",)),
    ("Gross profit", ("GrossProfit",)),
    ("Operating income", ("OperatingIncomeLoss",)),
]

ComparisonMode = Literal["prior_comparable", "prior_period", "lookback"]


def _as_decimal(value: Any) -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def _parse_date(value: Any) -> date | None:
    raw = str(value or "").strip()[:10]
    if not raw:
        return None
    try:
        return datetime.strptime(raw, "%Y-%m-%d").date()
    except Exception:
        return None


def duration_days(fact: dict[str, Any]) -> int | None:
    start = _parse_date(fact.get("start"))
    end = _parse_date(fact.get("end"))
    if start and end and end >= start:
        return (end - start).days
    return None


def duration_bucket(days: int | None) -> str:
    if days is None:
        return "instant"
    if days <= 50:
        return "month"
    if days <= 120:
        return "quarter"
    if days <= 200:
        return "semiannual"
    if days <= 310:
        return "nine_month"
    return "annual"


def durations_compatible(current_days: int | None, prior_days: int | None) -> bool:
    if current_days is None and prior_days is None:
        return True
    if current_days is None or prior_days is None:
        return False
    return abs(current_days - prior_days) <= 20


def format_financial(value: Any, unit: str | None = None, *, metric: str | None = None) -> str:
    amount = _as_decimal(value)
    if amount is None:
        return "—"
    unit_l = (unit or "").lower()
    metric_l = (metric or "").lower()
    number = float(amount)
    share_unit = "share" in unit_l or "/shares" in unit_l or metric_l.startswith("eps")
    if share_unit:
        return f"${number:.2f}/share"
    abs_n = abs(number)
    sign = "-" if number < 0 else ""
    if "usd" in unit_l or unit in {None, "", "USD"}:
        if abs_n >= 1_000_000_000:
            return f"{sign}${abs_n / 1_000_000_000:.1f}B"
        if abs_n >= 1_000_000:
            return f"{sign}${abs_n / 1_000_000:.1f}M"
        if abs_n >= 10_000:
            return f"{sign}${abs_n:,.0f}"
        return f"{sign}${abs_n:,.2f}"
    if abs_n >= 1_000_000_000:
        return f"{sign}{abs_n / 1_000_000_000:.1f}B {unit}".strip()
    if abs_n >= 1_000_000:
        return f"{sign}{abs_n / 1_000_000:.1f}M {unit}".strip()
    return f"{number:,.0f} {unit or ''}".strip()


def format_pct(value: float | None) -> str:
    if value is None:
        return "—"
    return f"{value:+.1f}%"


def format_delta(value: float | None, unit: str | None = None, *, metric: str | None = None) -> str:
    if value is None:
        return "—"
    formatted = format_financial(value, unit, metric=metric)
    if value > 0 and not formatted.startswith("-") and formatted != "—":
        return f"+{formatted}"
    return formatted


def period_label(fact: dict[str, Any] | None) -> str:
    if not fact:
        return "—"
    end = _parse_date(fact.get("end"))
    start = _parse_date(fact.get("start"))
    fp = str(fact.get("fp") or "").upper()
    fy = fact.get("fy")
    days = duration_days(fact)
    bucket = duration_bucket(days)
    end_txt = end.strftime("%b %d, %Y") if end else str(fact.get("end") or "")
    fy_txt = f"FY {fy}" if fy else ""
    if bucket == "instant":
        bits = [fp or fy_txt, f"as of {end_txt}".strip()]
        return " · ".join(b for b in bits if b)
    if bucket == "quarter":
        horizon = "3 months"
    elif bucket == "semiannual":
        horizon = "6 months"
    elif bucket == "nine_month":
        horizon = "9 months"
    elif bucket == "annual":
        horizon = "12 months"
    else:
        horizon = f"{days} days" if days else "period"
    span = f"{horizon} ended {end_txt}"
    if start and end:
        span = f"{horizon} ended {end_txt}"
    head = fp if fp and fp != "FY" else fy_txt
    if fp == "FY" or bucket == "annual":
        head = fy_txt or "Annual"
    return " · ".join(b for b in (head, span) if b)


def _pct_change(current: Decimal | None, prior: Decimal | None) -> float | None:
    if current is None or prior is None or prior == 0:
        return None
    return float(((current - prior) / abs(prior)) * Decimal("100"))


def _same_fiscal_slot(current: dict[str, Any], candidate: dict[str, Any]) -> bool:
    cur_fp = str(current.get("fp") or "").upper()
    cand_fp = str(candidate.get("fp") or "").upper()
    if cur_fp and cand_fp:
        return cur_fp == cand_fp
    return True


def _fy(fact: dict[str, Any]) -> int | None:
    try:
        return int(fact.get("fy"))
    except Exception:
        end = _parse_date(fact.get("end"))
        return end.year if end else None


def _pick_prior(
    current: dict[str, Any],
    candidates: list[dict[str, Any]],
    *,
    comparison_mode: str,
) -> dict[str, Any] | None:
    cur_days = duration_days(current)
    pool = [
        c
        for c in candidates
        if c is not current
        and c.get("unit") == current.get("unit")
        and c.get("end") != current.get("end")
        and durations_compatible(cur_days, duration_days(c))
        and duration_bucket(duration_days(c)) == duration_bucket(cur_days)
    ]
    if not pool:
        return None
    mode = comparison_mode or "prior_comparable"
    cur_fy = _fy(current)
    cur_end = _parse_date(current.get("end"))

    if mode == "prior_comparable":
        year_matches = []
        for cand in pool:
            if not _same_fiscal_slot(current, cand):
                continue
            cand_fy = _fy(cand)
            if cur_fy is not None and cand_fy is not None and cand_fy == cur_fy - 1:
                year_matches.append(cand)
                continue
            cand_end = _parse_date(cand.get("end"))
            if cur_end and cand_end:
                delta = abs((cur_end - cand_end).days)
                if 330 <= delta <= 400:
                    year_matches.append(cand)
        if year_matches:
            year_matches.sort(key=lambda s: str(s.get("end")), reverse=True)
            return year_matches[0]
        return None

    # prior_period / lookback: immediately earlier equal-duration fact only.
    earlier = [c for c in pool if str(c.get("end") or "") < str(current.get("end") or "")]
    if not earlier:
        return None
    earlier.sort(key=lambda s: str(s.get("end")), reverse=True)
    return earlier[0]


def build_kpi_rows(
    xbrl_facts: list[dict[str, Any]],
    *,
    ticker: str | None = None,
    comparison_mode: str = "prior_comparable",
) -> list[dict[str, Any]]:
    """Build current/prior/delta rows from tagged facts. Never invent or mix durations."""
    scoped = [f for f in xbrl_facts if not ticker or f.get("ticker") == ticker]
    by_concept: dict[str, list[dict[str, Any]]] = {}
    for fact in scoped:
        concept = str(fact.get("concept") or "")
        by_concept.setdefault(concept, []).append(fact)

    rows: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for label, aliases in KPI_CONCEPTS:
        series: list[dict[str, Any]] = []
        for alias in aliases:
            series.extend(by_concept.get(alias, []))
        dated = [s for s in series if s.get("end") is not None and s.get("value") is not None]
        if not dated:
            continue
        dated.sort(key=lambda s: str(s.get("end")), reverse=True)
        latest_end = str(dated[0].get("end"))
        current_slice = [s for s in dated if str(s.get("end")) == latest_end]
        # One row per duration bucket at the latest date (quarter vs YTD).
        buckets: dict[str, dict[str, Any]] = {}
        for fact in current_slice:
            bucket = duration_bucket(duration_days(fact))
            buckets.setdefault(bucket, fact)
        for bucket, current in buckets.items():
            key = (label, bucket)
            if key in seen:
                continue
            seen.add(key)
            prior = _pick_prior(current, dated, comparison_mode=comparison_mode)
            cur_val = _as_decimal(current.get("value"))
            prior_val = _as_decimal(prior.get("value")) if prior else None
            comparable = prior is not None and prior_val is not None
            delta = None if not comparable or cur_val is None else float(cur_val - prior_val)
            metric_label = label
            if bucket in {"quarter", "nine_month", "semiannual", "annual"} and len(buckets) > 1:
                metric_label = f"{label} ({bucket.replace('_', ' ')})"
            unit = str(current.get("unit") or "")
            rows.append(
                {
                    "metric": metric_label,
                    "concept": current.get("concept"),
                    "unit": unit,
                    "currentValue": float(cur_val) if cur_val is not None else None,
                    "currentDisplay": format_financial(cur_val, unit, metric=label),
                    "currentPeriod": current.get("end") or current.get("fy"),
                    "currentPeriodLabel": period_label(current),
                    "currentForm": current.get("form"),
                    "currentAccession": current.get("accn"),
                    "currentFp": current.get("fp"),
                    "currentStart": current.get("start"),
                    "currentDurationDays": duration_days(current),
                    "priorValue": float(prior_val) if prior_val is not None else None,
                    "priorDisplay": format_financial(prior_val, unit, metric=label) if comparable else "—",
                    "priorPeriod": (prior or {}).get("end") or (prior or {}).get("fy"),
                    "priorPeriodLabel": period_label(prior) if prior else "Comparable not established",
                    "priorForm": (prior or {}).get("form"),
                    "priorAccession": (prior or {}).get("accn"),
                    "priorFp": (prior or {}).get("fp"),
                    "priorStart": (prior or {}).get("start"),
                    "priorDurationDays": duration_days(prior) if prior else None,
                    "delta": delta,
                    "deltaDisplay": format_delta(delta, unit, metric=label) if comparable else "—",
                    "pctChange": _pct_change(cur_val, prior_val) if comparable else None,
                    "pctChangeDisplay": format_pct(_pct_change(cur_val, prior_val) if comparable else None),
                    "comparable": comparable,
                    "durationBucket": bucket,
                    "comparisonMode": comparison_mode,
                    "verified": True,
                }
            )
    return rows
