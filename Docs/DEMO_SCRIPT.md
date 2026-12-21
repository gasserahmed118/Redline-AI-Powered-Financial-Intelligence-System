# Demo Script

This is a face-cam recording script for the owner. It does not claim that a video has been recorded. Use fake or replay mode unless you intentionally want a live free-model smoke test.

## Product UI vs operator diagnostics

The Redline **website UI is product-facing**. Do not narrate developer internals from the screens. Keep these details in this script, `docs/ARCHITECTURE.md`, terminal demos, and Settings is no longer a developer console.

Out of the product UI (still available in APIs, logs, and docs):

- Model IDs, providers, fallback plans, and `MODEL_MODE` / OpenRouter / HF configuration
- API base URLs, OpenAPI (`/docs`), `.env`, Docker-free startup commands
- Token/cost fields, storage/database mode, in-memory store notes
- Raw JSON payloads (Export package still downloads a structured file without calling it JSON in the UI)
- Framework names, stack diagnostics, and implementation agent IDs

In the product UI, narrate the journey: understand Redline → choose a company → analyze live or sample → review findings and evidence → Download PDF → approve or reject.

## Shot List

1. Face-cam intro: explain Redline in one sentence.
2. Terminal (operator only): start local services with `.\scripts\dev.ps1` (no Docker). Mention API `http://localhost:8000`, UI `http://localhost:5173`, and `MODEL_MODE=fake` here — not on camera in Settings.
3. Browser: open Overview; primary **Analyze Live Data** (or explain it is disabled if keys missing) and secondary **Run Sample Demo**.
4. Companies: show paginated SEC catalog search, exchange filter, Analyze.
5. Progress overlay: real stages for live; fast finish for Sample Demo; report opens automatically.
6. Briefing: label Live vs Sample; Sources retrieved at; open evidence; **Download PDF**.
7. Review: Continue to Review; show exact message; approve/reject (never auto-approved).
8. Operator terminal (optional): `model_health.py` and `resolve_free_model_plan.py` — never in customer UI.
9. Wrap-up: architecture, evaluation, and limitations (docs / terminal).

## Checklist Before Recording

- `.env` exists from `.env.example`.
- `MODEL_MODE=fake` for Sample Demo; for live recording set `OPENROUTER_API_KEY`, `SEC_USER_AGENT`, PLAN_A–E, `MODEL_MODE=live`, `DATA_MODE=live`.
- Backend deps installed (`backend/requirements.txt` + `requirements-dev.txt` via `.venv`).
- Frontend deps installed: `cd frontend && npm install`.
- API reachable at `http://localhost:8000/health` and docs at `http://localhost:8000/docs`.
- UI reachable at `http://localhost:5173`.
- Run `make test` and `make eval` before quoting metrics.
- No Docker / Postgres / Mailpit / Phoenix required.

## Exact Demonstration Sequence

### 1. Start Fake Mode

```powershell
Copy-Item .env.example .env -ErrorAction SilentlyContinue
$env:MODEL_MODE = "fake"
.\scripts\dev.ps1
```

Narration (product):

"Redline is evidence-grade change intelligence for SEC filings and Federal Register updates. I will run the guided demo so you can see analysis, evidence, and approval."

Narration (operator, optional cutaway):

"This recording uses fake mode — zero model cost, no Docker, no external infrastructure. Status and cost live on `/status`, not in the product chrome."

### 2. Show Timeline Parallel Analysts

From the dashboard, click **Run Guided Demo**, then open the run timeline.

Narration:

"Planning and collection happen first, then analysis lanes fan out in parallel: filing language, reported numbers, and Federal Register exposure. Later gates verify, draft, challenge, and prepare approval."

### 3. Open Briefing Citation

Open the briefing, click a citation, use **Copy citation**, optionally **Export briefing**.

Narration:

"A finding is not meant to stand alone. The evidence viewer shows the source type, section, and the excerpt a reviewer can inspect."

### 4. Show Verification Badges

Point at numbers-verified / source-backed / conflict / needs-review states.

Narration:

"Redline separates verification states. That distinction matters more than a fluent summary."

### 5. Show Adversarial Containment

```powershell
$env:PYTHONPATH="backend"
.\.venv\Scripts\python.exe -m pytest backend\tests\test_sanitize.py backend\tests\test_ssrf.py backend\tests\test_policy.py backend\tests\test_taint.py -q
```

Narration:

"Source text is untrusted. Sanitization, SSRF checks, taint, and fail-closed policy contain the blast radius."

### 6. Show Approvals Exact Message

Open Approvals. Inspect the exact message; approve or reject.

Narration:

"Approvals are based on the exact message that would be sent. Reviewers can inspect, edit, approve, or reject before anything leaves the system."

### 7. Wrap-Up

Mention architecture docs, evaluation results from actual commands, and known limitations (in-memory demo store, free-tier optional live path). Operator diagnostics: `/status`, OpenAPI `/docs`, model routing, and cost accounting remain documented outside the product UI.
