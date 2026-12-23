# The Tribunal - project instructions

Detailed requirements are in `context/CONTEXT.md` and `specification/` (PROJECT_SPEC, AGENT_PROTOCOL, UI_SPEC, ARCHITECTURE, DECISIONS, API_CONTRACT). Read the relevant document before changing behaviour. Do not duplicate them here.

- **Precedence (API_CONTRACT section 1):** API_CONTRACT governs API and database shapes; AGENT_PROTOCOL governs agent behaviour; DECISIONS governs technology choices.
- **Status:** the specifications describe themselves as pending final human review and subject to implementation verification. Treat them as the requirements to implement, but do not treat them as final.
- If code and a specification disagree, stop and ask; do not silently change either. Never modify the specifications unless explicitly asked.

## 1. Purpose and case
A web app in which four advocate LLM agents (two defence, two prosecution) argue case TRB-JS-001 (the judgment of Jon Snow) and three independent judge agents each issue a separate verdict. The canonical decision under review: "Jon Snow intentionally stabbed Daenerys in the throne room after the fall of King's Landing." The judgment is moral and political, not criminal law. The human keeps final judgment.

## 2. Agents
- Advocates: ADV-01 Jon Snow (defence), ADV-02 Tyrion Lannister (defence), ADV-03 Daenerys Targaryen (prosecution), ADV-04 Grey Worm (prosecution).
- Judges: JUD-01 Judge A (Kant-inspired: Duty and Right), JUD-02 Judge B (Mill-inspired: Harm and Liberty), JUD-03 Judge C (Arendt-inspired: Power and Responsibility). Judges must not claim to be, or to know the verdict of, the philosophers.

## 3. Evidence and verdicts
- Canonical evidence boundary (exact string, API_CONTRACT sections 7.2-7.3): `HBO television series through Season 8, Episode 6`. PROJECT_SPEC section 2.1 names the episode: "The Iron Throne".
- Permitted evidence (AGENT_PROTOCOL section 11): the official agreed facts, and events from the HBO television series within that boundary.
- Excluded (AGENT_PROTOCOL section 11, CONTEXT section 5): novel-only events, actor and writer interviews, fan theories, modern criminal law.
- Permitted verdicts are exactly `JUSTIFIED` or `NOT JUSTIFIED`.

## 4. Isolation and no aggregation
- Advocates never see each other's output. Judges never see each other's output, verdict or reasoning.
- Each judge receives the same canonical charge sheet and all four validated advocate arguments. The judge packages are identical (the advocate-argument block byte-identical) apart from each judge's own profile and identity.
- Isolation must be enforced by code and tested against the actual constructed input packages, not merely requested in prompts.
- There is never a combined, majority, averaged or winning verdict, in code, API or UI.

## 5. Approved stack
React, Vite, TypeScript (frontend, not started); FastAPI, Python 3.12 (backend); OpenRouter with model `qwen/qwen4-35b-a3b` (Qwen4 35B A3B); PostgreSQL (Supabase) with synchronous SQLAlchemy, the Psycopg driver and Alembic; Render hosting. Installed versions are SQLAlchemy 2.x and Psycopg 3 (an implementation detail, not in the specs). Do not add or swap major technologies without approval.

## 6. Runs, attempts, failures
- Run statuses: CREATED, ADVOCATES_RUNNING, JUDGES_RUNNING, COMPLETED, INCOMPLETE, FAILED, INTERRUPTED. INCOMPLETE and INTERRUPTED are settled but resumable; COMPLETED and FAILED are final; FAILED is for unrecoverable setup or dispatch failure only.
- Agent statuses: PENDING, RUNNING, COMPLETED, FAILED, TIMED_OUT, INVALID_OUTPUT.
- Error codes: PROVIDER_ERROR, INTERNAL_ERROR, PROCESS_INTERRUPTED (all FAILED); TIMEOUT (TIMED_OUT); OUTPUT_PARSE_ERROR, SCHEMA_VALIDATION_FAILED (INVALID_OUTPUT).
- Every attempt gets its own `agent_executions` row; earlier attempts are never overwritten. Failures are never turned into arguments or verdicts.
- Timeout: `TRIBUNAL_AGENT_TIMEOUT_SECONDS` (positive integer, default 120) bounds one provider request; expiry cancels it and gives TIMED_OUT / TIMEOUT.
- The settlement rule runs when no attempt is PENDING or RUNNING (API_CONTRACT section 8.2).

### Retry policy
- **There are no automatic retries.** Not in the provider adapter, not in orchestration. The adapter does not retry requests independently, and there is no model fallback.
- A retry or start is user-initiated only, through `POST /api/runs/{run_id}/retry/{agent_id}`. Maximum two attempts per agent per run.
- **Unresolved wording conflict (needs human review):** DECISIONS ADR-001 says to apply "controlled retry behaviour" to provider requests, while AGENT_PROTOCOL section 12.5 says "The backend never retries automatically." The code follows the stricter reading (no automatic retries). Do not change either document or add adapter-level retries without a human decision.

### Retry eligibility (API_CONTRACT section 10)
- Retryable latest-attempt statuses: FAILED, TIMED_OUT, INVALID_OUTPUT. A COMPLETED attempt is never retried.
- Accepted only while the run is INCOMPLETE or INTERRUPTED, and fewer than two attempts used.
- Advocates are locked once any judge attempt exists (a new run is required). Judges need four COMPLETED advocate attempts.
- Advocate failure blocks judge execution. A judge failure never erases other judges' successful results.
- An agent with no attempt record is started as attempt 1 (START); a START does not consume the retry.

### Reconciliation (API_CONTRACT section 11, ADR-009)
Runs before the backend accepts requests. It handles runs in CREATED, ADVOCATES_RUNNING or JUDGES_RUNNING and both PENDING and RUNNING attempts (FAILED / PROCESS_INTERRUPTED; run INTERRUPTED). It makes no provider calls and replays nothing, writes audit events, does not reopen settled INCOMPLETE runs and never marks a run COMPLETED.

## 7. Security and request integrity
- Never commit credentials, API keys, the access code or `DATABASE_URL`. Never expose them in code, logs, exceptions, API responses or tests. Never log raw prompts or generated content (the required audit persistence in the database is separate).
- **`.env` rule for Claude:** Claude must not create or modify the real `.env`; only `.env.example` with placeholders. This restricts Claude's actions only; the human user configures their own local `.env` (see the README).
- No live OpenRouter calls and no Supabase or cloud connections unless the human separately authorises them.
- **Access code:** `TRIBUNAL_ACCESS_CODE`, sent in the `X-Tribunal-Access-Code` header. Compare in constant time; check it first, before any other request processing (HTTP 401). Never log, store, audit or return it. The frontend keeps it in memory only.
- **Daily limit:** at most three new runs per UTC day (`TRIBUNAL_DAILY_RUN_LIMIT`, default 3), HTTP 429, enforced atomically in PostgreSQL with `pg_advisory_xact_lock`. Retries do not count.
- **Run creation order:** access code, then body validation, then `Idempotency-Key` lookup, then daily quota, then run creation. The same key with the same body returns the existing run (HTTP 200, no quota used); the same key with a different body returns 409 `IDEMPOTENCY_CONFLICT`.
- **Canonical charge sheet:** `case_id`, `defendant`, `deceased`, `decision`, `question` and `evidence_boundary` are immutable server-side values. Submitted values must match exactly, or HTTP 422.
- **`notes`:** untrusted, audit-only, retained permanently. Never include notes in any agent input. They are readable by every holder of the shared access code (so the UI warns users not to enter sensitive information).
- Audit records must let the exact agent input and output be reconstructed (ADR-011). `raw_output` is stored but never returned by any API endpoint.

## 8. Development rules
- Inspect existing code before editing; follow the specifications.
- Work in small tasks with tests; run the full suite (`.venv/Scripts/python -m pytest`) before reporting. On this Windows machine use the `.venv` Python, not bare `python`.
- Do not add dependencies unnecessarily. Tests must need no network or credentials.
- Do not claim something is verified (PostgreSQL, live OpenRouter, deployment) unless it was.

## 9. Git discipline
- Run `git status` before starting work.
- Keep commits meaningful and explain what changed and why.
- Never rewrite history to misrepresent development dates.
- Do not commit or push unless asked.

## 10. Workflow
Plan, implement, verify, then stop for human review before the next major task.

## Current verified project progress
- Milestone 1 documentation committed and pushed as 4d6b96e.
- Milestone 2 Task 1, FastAPI backend foundation, committed as bf2d18c.
- CLAUDE.md first committed as 0785291.
- Milestone 2 Task 2, PostgreSQL database foundation (SQLAlchemy models, Alembic migration), committed as c053e69.
- Asynchronous OpenRouter provider adapter (backend/app/providers/, tests/test_openrouter_provider.py) committed and pushed as 59034cd. It uses httpx.AsyncClient with one total asyncio.timeout deadline, strict JSON Schema requests, no retries and no model fallback.
- CLAUDE.md aligned with the specifications, committed as fc2f5c5.
- Advocate-agent layer (backend/app/agents/, tests/test_agents_registry.py, tests/test_advocate_*.py) implemented locally but NOT YET COMMITTED. It has the four advocate definitions and profiles, prompt construction, structural output validation, and single-attempt execution with persistence and audit events.
- Prompt version 1.0.0 is frozen. Approved digest: sha256:1de553076f9824ade29d35cbfe7584354fb44cdfe6f52121361159298b0d63a7. Any wording change needs human review, a new PROMPT_VERSION and an appended digest in tests/test_advocate_prompts.py; never replace an existing digest.
- Git state when last checked: HEAD fc2f5c5 on main; the advocate layer and progress documentation are uncommitted.
- Tests: 301 passed in the last full run with warnings treated as errors (173 existing, 128 new). Provider tests use mocks.
- Not yet verified: no live OpenRouter request has been made, strict OpenRouter schema compatibility is unknown (ADR-007), and nothing has been run against a real PostgreSQL server.
- Not yet implemented: judges, run orchestration, settlement, reconciliation, the Tribunal HTTP endpoints (only GET /api/health exists), React frontend.
- Next: human review and commit of the advocate layer. The live OpenRouter verification needs separate human authorisation.
- The application has not been deployed.
