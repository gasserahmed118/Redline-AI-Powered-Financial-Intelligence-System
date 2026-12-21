# Redline Architecture

Redline is a FastAPI backend plus a React/Vite frontend. Runtime state for demos lives in an in-memory application store with fixture-backed collection; no Docker, Postgres, Mailpit, or Phoenix is required. The product goal is evidence-grade change intelligence for SEC filings and Federal Register material: every briefing claim should be tied to source support, verification state, and an approval path before external action.

## Product UI vs operator surface

The React UI is intentionally **product-facing**. Model mode, provider plans, API URLs, OpenAPI docs, `.env`, cost totals, storage mode, and framework diagnostics are **not** shown in the website. Those remain available to operators via `/status`, `/docs`, environment configuration, this architecture document, and `docs/DEMO_SCRIPT.md`. The frontend still calls `/status` internally to show a simple Ready / Paused workspace state.

## Workflow

```mermaid
flowchart TD
    User[Analyst / Owner] --> UI[React frontend]
    UI --> API[FastAPI API]
    API --> Orchestrator[Workflow orchestrator]

    Orchestrator --> Router[Zero-cost model router A-E]
    Router --> OR[OpenRouter free slots]
    Router --> HF[HF free quota]
    Router --> FailLive[Fail live with Retry / Sample Demo]

    Orchestrator --> Planner[Planner agent]
    Planner --> Plan[Scoped work plan]

    Orchestrator --> Collect[Live or sample collection]
    Collect --> Catalog[SEC company catalog cache]
    Collect --> SEC[SEC EDGAR submissions / facts / HTML]
    Collect --> FR[Federal Register API]
    Collect --> Chunk[Chunk + context budget]
    Collect --> Parse[Parse and normalize]
    Parse --> Diff[Diff and section matching]
    Parse --> XBRL[XBRL / inline XBRL reconciliation]

    Orchestrator --> Risk[Risk analyst]
    Orchestrator --> Numbers[Numbers analyst]
    Orchestrator --> Regulatory[Regulatory analyst]
    Risk --> Editor[Editor agent]
    Numbers --> Editor
    Regulatory --> Editor
    Editor --> Critic[Critic agent]
    Critic --> Ground[Citation grounding]
    Ground --> Briefing[Evidence briefing]
    Briefing --> PDF[Professional PDF export]

    Briefing --> Policy[Fail-closed policy engine]
    Policy --> Approval[Human approval always pending]
    Approval --> Actions[Report / simulated action]
    Briefing --> Storage[(In-memory store / fixtures)]
    API --> Storage
```

Live company analysis returns a run ID promptly and continues retrieval/LLM work in the background. The UI polls timeline stages. Sample Demo remains synchronous and deterministic. No run is auto-approved.

## Agent Roles

- Planner: scopes the run from user intent and watchlist context. The Planner should receive task context, not raw document bytes.
- Analyst agents: focused lanes (risk language, numeric reconciliation, regulatory exposure), run in parallel.
- Editor: consolidates findings into briefing claims.
- Critic: checks consolidated claims for unsupported assertions or conflicts.
- Grounding: rejects hallucinated evidence IDs; every accepted finding must reference known evidence.
- Policy engine: deterministic gate — allow, deny, or require human approval.

## Deterministic vs LLM Boundary

Collection, parsing, section diffing, XBRL matching, grounding heuristics, policy, PDF generation, and action dispatch are deterministic code. LLM pockets are fenced: Planner (trusted brief only), quarantined Analysts (no tools), Editor, Critic. Large filings are chunked and context-budgeted; entire documents are never sent in one model request.

## Trust Boundaries

- Planner never sees untrusted document bytes.
- Document-derived findings are marked tainted.
- Consequential actions require allowlisted recipients and/or human approval with exact rendered bytes.
- Model routing refuses non-zero pricing and attempts PLAN_A → E in order.
- Live mode never silently presents fixture/replay data as live.

## Storage and Local Runtime

- Default demo path: in-memory store + fixtures under `backend/fixtures`.
- Official SEC catalog is cached under `data/cache/sec` with a 24h TTL; curated ticker map is offline last-resort only.
- Optional `DATABASE_URL` is reserved for future persistence; the official localhost demo does not require an external database.
- SMTP settings default to localhost and degrade to a fake send when no local listener is present (never claimed as delivered).

## API Contract

Frontend talks to FastAPI at `http://localhost:8000` (`VITE_API_URL`). Key resources: `/dashboard`, `/status`, `/watchlist`, `/companies/catalog`, `/companies/search`, `/runs`, `/runs/{id}/briefing`, `/reports/{id}/pdf`, `/approvals`, `/actions`, `/contacts`.

## Evolution Path

If the product outgrows the demo store, add durable persistence and observability later — without requiring Docker for the submission path.
