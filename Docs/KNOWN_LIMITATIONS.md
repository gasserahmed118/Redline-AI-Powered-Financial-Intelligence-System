# Known Limitations

Redline is currently a development/demo project. These limitations should be reviewed before presenting it as production-ready.

## Free-Tier Models

- Live mode depends on five configured zero-cost OpenRouter slots (`PLAN_A`–`E`) and/or Hugging Face free quota.
- Free models can change capabilities, rate limits, or availability without notice — re-run `resolve_free_model_plan.py` before recording.
- When every live model fails, Redline marks the live run failed and offers Retry or Sample Demo. It does **not** silently serve fixture data as live.
- Use `MODEL_MODE=fake` with **Run Sample Demo** for predictable demos and offline development.

## Live Official Retrieval

- SEC fair-access requires a declared `SEC_USER_AGENT` and internal ≤8 req/s throttling.
- Catalog refresh can fail; last-good cache and curated offline map are fallbacks for search only.
- Federal Register searches may honestly return zero relevant documents — never fabricate regulatory hits.
- Large filings are chunked; context budgets apply before LLM calls.

## Professional PDF

- PDF export uses reportlab with locally available fonts (Windows system fonts when present).
- Layout follows `design_reference/report_reference.pdf` geometry (landscape 1440×810, cream field, framed grid, L-corners, triangles, serif hierarchy) with Redline branding and live `ReportDocument` content.
- Financial amounts are formatted professionally (`$364.4B`, `$6.88/share`); raw floats and unified-diff markers are rejected.
- Clickable citation URLs depend on reportlab link annotations; verify in a PDF reader after generation.

## Report synthesis

- Live runs call OpenRouter PLAN A→E after verification to author narrative fields on a strict `ReportDocument`.
- KPI arithmetic remains deterministic from XBRL; the model may interpret but cannot invent amounts.
- Free models can truncate JSON; Redline retries, salvages partial JSON, and failovers. If every slot fails, the run fails explicitly while preserving collected sources.
- Model IDs appear only under `/observability/runs/{id}`, never on customer briefing/review surfaces.

## Review and sharing

- Live analysis queues a report review with no default recipient.
- Approval does not send email. PDF download and optional Share are available only after approval.
- Unresolved conflicts block approval until the reviewer marks them resolved.
- When SMTP is localhost/unset, the product states `Email delivery is not connected` and never claims a message was sent.


## Optional Docling Support

- Docling is an optional backend extra: `pip install -e ".[docling]"`.
- Core tests and fake/replay demos should not require Docling.
- PDF extraction quality may vary by filing format, scan quality, and layout complexity.

## XBRL Is Not Universal

- Not every numeric claim has a clean XBRL or inline-XBRL fact.
- Companies may use extension tags, changed contexts, restatements, or non-standard presentation.
- Numeric badges should distinguish `XBRL`, `Inline XBRL`, `Source`, `Unverified`, and `Conflict` states.
- Claims without reliable numeric reconciliation must stay reviewable and should not be overstated.

## Citation Anchors

- Citation anchors are typed, but not every source can provide a precise PDF bounding box.
- EDGAR HTML spans and section fallbacks may be used when precise coordinates are unavailable.
- Section fallback is weaker evidence than an exact span or verified numeric fact.
- Production workflows should store source hashes and citation-span hashes to reduce citation drift.

## Windows Notes

- Prefer `scripts/dev.ps1` for local startup (API + UI, no Docker).
- PowerShell: `$env:NAME = "value"` for the current shell.
- If `make` is unavailable, run `.\.venv\Scripts\python.exe -m uvicorn ...` and `npm run dev` from `frontend` directly.
- Path examples use PowerShell and POSIX where useful.
- Console scripts use ASCII arrows so `model_health.py` works under cp1252.

## Python Version

- Python 3.13 is preferred for the project environment.
- The backend package currently declares `requires-python = ">=3.12"`.
- Keep local virtual environments consistent across backend tests, API runs, and evaluator runs.

## Current Implementation Scope

- The lightweight orchestrator stores run records in memory for demos; live runs use asyncio background tasks (no external queue).
- The frontend includes mock fallback data when the backend is unreachable.
- No Docker, Postgres, Mailpit, or Phoenix is required for the official submission path.
- Approval byte hashing and immutable audit logs are production-hardening items.
