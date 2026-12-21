# Security

Redline treats external documents, model outputs, browser input, and action payloads as untrusted until deterministic controls prove otherwise. The security goal is containment: model-assisted analysis can help draft and rank findings, but deterministic checks and human approvals control what is fetched, trusted, rendered, and sent.

## Agents Rule of Two [A,B]

Redline's agent posture follows a Rule of Two:

- A: an LLM-facing agent may propose, summarize, or critique.
- B: an independent deterministic control must verify, constrain, or approve before the result becomes evidence or an external action.

Examples:

- Planner plus deterministic collection: Planner scopes work, but source fetching stays behind allowlisted deterministic code.
- Analyst plus citation verifier: Analyst text is not evidence unless backed by source spans, section fallbacks, or numeric reconciliation states.
- Editor plus Critic: Editor drafts claims, Critic looks for unsupported claims and conflicts.
- Action draft plus policy approval: Action bytes must pass policy and, outside demo/fake allowances, require human approval.

## Threat Model

Redline considers these primary threats:

- Prompt injection in SEC filings, Federal Register material, HTML, PDFs, or cached fixtures.
- Model output attempting to add hidden links, image beacons, unsupported claims, or action instructions.
- SSRF through user-provided or source-provided URLs.
- Paid model usage through misconfigured OpenRouter pins.
- Silent presentation of fixture/replay data as live analysis.
- Tainted document text escaping into privileged actions.
- Unicode control characters, bidirectional markers, or hidden text changing rendered meaning.
- Approval bypass or mismatch between reviewed bytes and executed bytes.
- Citation drift, where a claim points to a broad section or shifted source span instead of exact evidence.
- Local development leakage through logs, traces, or email integration.

## Implemented Controls

- Taint marker: `backend/app/security/taint.py` carries source and taint metadata for untrusted values.
- Policy fail-closed: `PolicyEngine` denies unknown action types, denies tainted payloads, denies malformed email actions, and requires approval by default.
- Exact approval bytes: the frontend approvals page displays `renderedActionBytes` and allows edit/approve/reject flows against the bytes shown to the reviewer.
- Unicode stripping: sanitizer removes zero-width and control unicode while preserving normal whitespace needed for text.
- HTML tag stripping: sanitizer removes short tags before downstream processing.
- SSRF allowlist: URL checks require `http` or `https`, approved government/model host suffixes, and non-private resolved IPs.
- Zero-cost enforcement: OpenRouter pins are accepted only when pricing is zero; paid models are rejected.
- Replay/fake mode: demos and tests can run without live model calls or network spending.
- Demo auto-approval is disabled by default (`DEMO_AUTO_APPROVE=false`). Product runs always stop at pending human review.
- Model output is treated as untrusted prose: deterministic policy and evidence structures own actions and citations.
- Live analysis refuses to present fixture/replay results as live when models or retrieval fail.

## Required Controls For Production Hardening

- No markdown images from model output. Model-authored markdown should either disallow images or strip `![](...)` before rendering or sending.
- Approval exact-byte binding. Store a hash of the reviewed bytes and execute only the same bytes unless a new approval is recorded.
- Immutable audit trail. Persist approvals, edits, denials, reviewer identity, timestamps, and byte hashes in durable storage (demo path uses in-memory records).
- Stronger taint propagation. Enforce taint state across service boundaries and prevent tainted data from entering action payloads by type, not convention.
- Citation hash verification. Store source document hashes and source-span hashes alongside claims.
- Recipient allowlists. Email and sheet actions should require configured internal destinations or explicit high-trust approvals.
- Rate limits and request size caps. Protect public API routes and parser inputs.
- Secret handling review. Keep API keys in `.env` or a managed secret store; do not commit live credentials.
- Browser rendering hardening. Keep evidence excerpts as escaped text, not trusted HTML.

## Deferred Items

- Full durable approval ledger.
- Persistent run state and replayable workflow events.
- Fine-grained authorization for multi-user deployments.
- Per-source fetch quotas and backoff budgets.
- Strong PDF coordinate verification for every citation.
- Dedicated red-team corpus for prompt injection and evidence spoofing.
- SBOM/dependency scanning in CI.

## Reporting Issues

For private projects, report issues to the repository owner or maintainer directly with:

- Affected route, component, or workflow.
- Steps to reproduce.
- Expected versus actual behavior.
- Whether live keys, external sources, or approval actions were involved.
- Any relevant logs with secrets removed.

Do not include live API keys, private filings, or confidential approval bytes in public reports.
