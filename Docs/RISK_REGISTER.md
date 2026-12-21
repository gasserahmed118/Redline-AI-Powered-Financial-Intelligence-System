# Risk Register

This register is shaped around the NIST AI RMF functions: Govern, Map, Measure, and Manage. Likelihood values are qualitative planning inputs, not measured incident rates.

| Function | Risk | Likelihood | Impact | Mitigation | Owner |
| --- | --- | --- | --- | --- | --- |
| Govern | Users treat Redline output as trading, legal, or compliance advice. | Medium | High | README and UI copy must state that Redline is a review aid, not a trading bot or legal adviser. Require human review for actions. | Product owner |
| Govern | Paid model usage occurs through misconfiguration. | Low | Medium | Enforce zero-price OpenRouter metadata checks, support fake/replay fallback, and document `$0.00` model policy. | Backend owner |
| Govern | Approval audit trail is incomplete in demo/in-memory flows. | Medium | High | Persist approvals, reviewer identity, byte hashes, and status transitions before production use. | Backend owner |
| Map | Prompt injection in filings or Federal Register text influences analysis. | High | High | Treat source text as tainted, sanitize unicode/tags, keep Planner away from raw document bytes, and require deterministic evidence checks. | Security owner |
| Map | Source or citation drift causes claims to point to weak evidence. | Medium | High | Store document hashes, typed citation anchors, section fallbacks, and verification states; route broad or conflicting citations to review. | Evidence owner |
| Map | XBRL coverage gaps leave numeric claims unverified. | Medium | Medium | Mark unverifiable claims explicitly, distinguish XBRL/inline-XBRL/source-supported badges, and require review for unsupported numbers. | Data owner |
| Measure | Evaluation metrics are copied from assumptions instead of actual runs. | Medium | Medium | Keep placeholders as `[fill after test run]`; require command output from `pytest`, `make eval`, or a dedicated evaluator. | Evaluation owner |
| Measure | Single-agent baseline is not maintained, weakening evidence of workflow value. | Medium | Medium | Run the same golden/adversarial corpus through a single-agent baseline and Redline workflow before publishing comparisons. | Evaluation owner |
| Measure | Adversarial corpus misses modern injection patterns. | Medium | High | Expand fixture set with hidden unicode, image beacons, action-instruction payloads, malformed URLs, and conflicting evidence. | Security owner |
| Manage | SSRF or disallowed fetches expose local services. | Low | High | Keep URL allowlist, scheme checks, and private IP blocking; add fetch-layer tests and logging. | Backend owner |
| Manage | Model output introduces unsafe markdown or tracking content. | Medium | Medium | Strip or reject model-authored markdown images and render excerpts as escaped text. | Frontend owner |
| Manage | Human approves bytes that differ from executed action. | Medium | High | Bind approval to exact rendered bytes with a hash and re-run approval after edits. | Workflow owner |
| Manage | Free-tier quotas interrupt live demo or evaluation. | High | Low | Use `MODEL_MODE=fake` or `MODEL_MODE=replay` for demos; reserve live mode for smoke tests with real keys. | Demo owner |
| Manage | Local secrets leak through committed `.env` or logs. | Medium | High | Keep `.env.example` empty, never commit `.env`, scrub logs, and use managed secrets for deployment. | Security owner |
