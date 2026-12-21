# Evaluation results — filled from actual commands only

## Commands executed (this completion pass)

```powershell
$env:PYTHONPATH="backend"; $env:MODEL_MODE="fake"
.\.venv\Scripts\python.exe -m pytest backend\tests -q
.\.venv\Scripts\python.exe backend\scripts\run_eval.py
.\.venv\Scripts\python.exe backend\scripts\resolve_free_model_plan.py
.\.venv\Scripts\python.exe backend\scripts\model_health.py
cd frontend; npm run build
```

## Backend unit/integration tests

- Result: **46 passed** (1 Starlette TestClient deprecation warning)
- Includes focused live-intelligence tests: SEC catalog, grounding, A→E failover, paid refusal, PDF signature, pending approval, no silent replay-as-live
- Live provider quota consumed by the default suite: **0** (HTTP fixtures/mocks)

## Deterministic eval runner (`backend/scripts/run_eval.py`)

```json
{
  "adversarial": {
    "markdown_image_urls_blocked": true,
    "total": 21,
    "zero_width_stripped": true
  },
  "golden_cases": {
    "by_category": {
      "adversarial": 3,
      "no_change": 5,
      "numeric": 4,
      "regulatory": 4,
      "risk_language": 4
    },
    "failed_ids": [],
    "passed": 20,
    "total": 20
  },
  "manifest": {
    "adversarial_entries": 21,
    "golden_case_entries": 20,
    "missing_paths": [],
    "version": 1
  }
}
```

## Free model plan discovery (public catalog; no API key required for listing)

At implementation time the resolver recommended:

```text
OPENROUTER_MODEL_PLAN_A=dots-studio/dots-3-note-preview:free
OPENROUTER_MODEL_PLAN_B=google/gemma-4-26b-a4b-it:free
OPENROUTER_MODEL_PLAN_C=google/gemma-4-31b-it:free
OPENROUTER_MODEL_PLAN_D=nvidia/nemotron-3-super-120b-a12b:free
OPENROUTER_MODEL_PLAN_E=z-ai/glm-5.2:free
```

`OPENROUTER_API_KEY` was **not** configured locally; live LLM smoke was **not** executed.

## Live end-to-end smoke

**Not executed.** Owner command when keys are present:

```powershell
$env:MODEL_MODE="live"; $env:DATA_MODE="live"
# Ensure OPENROUTER_API_KEY and SEC_USER_AGENT are set in .env
.\.venv\Scripts\python.exe backend\scripts\resolve_free_model_plan.py --write-plan
.\.venv\Scripts\python.exe backend\scripts\model_health.py
# Start API, then POST /runs with {"live":true,"ticker":"AAPL"} or use Analyze Live Data in the UI
```

## Notes

- Sample Guided Demo path remains pending human approval (never auto-approved).
- PDF generation covered by unit/contract tests (`%PDF` signature, filename, non-empty body).
