# Redline Backend

FastAPI + Pydantic v2 backend for evidence-grade SEC filing and Federal Register change intelligence. The model policy is zero-cost: `MODEL_MODE=auto` uses OpenRouter only when a free model can be proven from pricing metadata, otherwise it falls back to replay/fake deterministic behavior.

No Docker or external database is required for the official demo path. Runtime demo state uses an in-memory store plus fixtures.

## Start

From the repository root:

```powershell
.\scripts\dev.ps1
```

Or API only:

```powershell
$env:PYTHONPATH="backend"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

- API: http://localhost:8000
- Docs: http://localhost:8000/docs

## Package Layout

- `app/services`: deterministic fetch, parse, diff, retrieval, XBRL, grounding, cache, email, sheets, and report code.
- `app/agents`: agent wrappers plus fake/replay-safe model routing.
- `app/security`: taint tracking, sanitization, fail-closed policy, and SSRF allowlisting.
- `app/workflow`: async orchestrator for plan, collect, parse, analyze, verify, approve, and execute.
- `app/api`: FastAPI routers for health, status, watchlist, runs, approvals, briefings, actions, contacts, and observability.

## Development

```powershell
$env:PYTHONPATH="backend"
.\.venv\Scripts\pip.exe install -r requirements.txt -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest tests -q
```

Optional heavyweight extras are isolated in `pyproject.toml` (`embeddings`, `docling`). Core tests and fake runs do not require either extra.
