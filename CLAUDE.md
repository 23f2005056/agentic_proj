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
React, Vite, TypeScript (frontend); FastAPI, Python 3.12 (backend); OpenRouter with model `qwen/qwen4-35b-a3b` (Qwen4 35B A3B); PostgreSQL (Supabase) with synchronous SQLAlchemy, the Psycopg driver and Alembic; Render hosting. Installed versions are SQLAlchemy 2.x and Psycopg 3 (an implementation detail, not in the specs). Do not add or swap major technologies without approval.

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
- Accepted only while the run is INCOMPLETE or INTERRUPTED, fewer than two attempts used, and no other run is active.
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
- **Wrong codes** (API_CONTRACT section 3.2, backend/app/api/attempt_limit.py): 10 from one address within 15 minutes give HTTP 429 `RATE_LIMITED`, even for the right code. On Render the address is `CF-Connecting-IP`; never use `X-Forwarded-For` or, on Render, `request.client`. The counts are in memory, so the backend runs one worker.
- **Daily limit:** at most three new runs per UTC day (`TRIBUNAL_DAILY_RUN_LIMIT`, default 3), HTTP 429, enforced atomically in PostgreSQL with `pg_advisory_xact_lock`. Retries do not count.
- **Run creation order:** access code, then body validation, then `Idempotency-Key` lookup, then the active-run check (409 `RUN_ALREADY_ACTIVE`), then daily quota, then run creation. The same key with the same body returns the existing run (HTTP 200, no quota used); the same key with a different body returns 409 `IDEMPOTENCY_CONFLICT`.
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

## Current project progress
Commits on main:
- 4d6b96e: Milestone 1 documentation.
- bf2d18c: FastAPI backend foundation.
- 0785291, fc2f5c5: CLAUDE.md created, then aligned with the specifications.
- c053e69: PostgreSQL database foundation (SQLAlchemy models, Alembic migration).
- 59034cd: asynchronous OpenRouter provider adapter (backend/app/providers/). It uses httpx.AsyncClient with one total asyncio.timeout deadline, strict JSON Schema requests, no retries and no model fallback.
- 2c76e2c: advocate-agent layer (backend/app/agents/): definitions and profiles, prompt construction, structural output validation, single-attempt execution with persistence and audit events.
- a9fb3fc: advocate milestone progress documented.
- 2dd6980: orchestration and run lifecycle (backend/app/orchestration/, backend/app/api/, startup reconciliation, judge identities, approved specification amendments).
- e9c040c: test file cleanup.
- ab6fb84: the three judge agents (profiles, prompts, output schema, shared executor, `TribunalJudgeStage`).
- 388ff81: Stage A live verification script (backend/scripts/verify_live_judges.py), and `allow_fallbacks: false` in the provider adapter.
- 828dc28: Stage A report (docs/verification/STAGE_A_LIVE_JUDGE_VERIFICATION.md).
- 216b8e2: Stage B seven-agent live verification script (backend/scripts/verify_live_tribunal.py) and its mocked tests.
- d67dec5: sequential Stage B harness: one call at a time, and no provider-written error text in the exported evidence.
- c909eea: CLAUDE.md updated after the incomplete Stage B run.
- 70426b8: Stage B human review report, and CLAUDE.md updated after the completed run.
- aea5ae7: read-only React frontend (frontend/).
- 18c437d: local execution (start and manual retry), with the one-active-run and one-backend safeguards.
- 78edd1a: first real local run recorded.

Both prompt sets are frozen at version 1.0.0. Any wording change needs human review, a new version and an appended digest; never replace an existing digest.
- Advocates: PROMPT_VERSION, tests/test_advocate_prompts.py, sha256:1de553076f9824ade29d35cbfe7584354fb44cdfe6f52121361159298b0d63a7
- Judges: JUDGE_PROMPT_VERSION, tests/test_judge_prompts.py, sha256:46a2f52d808b01e733b16990cbf5e6060d1c61e4dc48f76aebbca1b99d0ff884

**Current milestone: local execution, implemented and used for its first real run.** Approved for LOCAL DEVELOPMENT ONLY: starting a run and retrying an agent from the frontend.
- **First real run through the application: 26 December 2026** (run `1e76bf47-38f5-438f-9a3b-c5237e430c96`), started by the user. All seven agents COMPLETED, one attempt each, strictly one at a time, in 338 seconds. The report is docs/verification/LOCAL_LIVE_RUN_VERIFICATION.md. Its content has not been reviewed, and its cost was not recorded.
- Its three verdicts are independent historical outputs, under the same rules as those of Stage B below. The records are in the local PostgreSQL database (container `tribunal-local-db`, volume `tribunal-local-data`): do not delete or change them.
- Real failures and retries have not occurred in the application; they are tested with mocked providers only.
- `Settings.local_execution_enabled` (backend/app/config.py) needs `TRIBUNAL_LOCAL_EXECUTION=true` and `ENVIRONMENT=development` set by name, because development is also the default. Production never registers the two POST routes, whatever the flag or a supplied judge stage says.
- In local execution the access code is checked first (401), then the caller: any address other than 127.0.0.1 or ::1 gets 404 (`require_local_caller`). A proxy on the same computer that sends no `X-Forwarded-For` looks local, and so does everyone if uvicorn trusts forwarded headers from any address.
- `LOCAL_MAX_CONCURRENT = 1` (backend/app/main.py): one provider call at a time in the process, across all runs and retries, in the order ADV-01 to ADV-04, then JUD-01 to JUD-03. A failed advocate does not stop the other advocates.
- `GET /api/health` adds `"local_execution": true` only while it is on. The frontend shows Start and Retry only then.
- Differences from the specifications, awaiting a human decision: they describe concurrent execution within a bound, and API_CONTRACT section 7.1 does not list the health field.
- **One active run** (API_CONTRACT section 5): a start, and also a retry, is refused with 409 `RUN_ALREADY_ACTIVE` while another run is CREATED, ADVOCATES_RUNNING or JUDGES_RUNNING. The check runs under the run-creation advisory lock (`lock_run_starts`), which must be taken before any row lock.
- **One executing backend per database** (API_CONTRACT section 11.3, backend/app/db/execution_lock.py): a session-level advisory lock, taken before reconciliation and held until shutdown. A second executing backend fails to start and changes nothing; a read-only backend skips reconciliation while the lock is held. The lock is checked before every start, retry and provider call.

**Public read-only deployment: prepared, not deployed** (docs/DEPLOYMENT.md). Render Static Site and Web Service, and Supabase through its session pooler.
- It was rehearsed only locally, on 26 December 2026, against a disposable PostgreSQL container with TLS. Render, Supabase and the `CF-Connecting-IP` behaviour are not verified.
- In production, startup and Alembic refuse a `DATABASE_URL` without `sslmode=verify-full` and a readable root certificate, or with port 6543 (`require_database_url` in backend/app/db/session.py).
- `/docs`, `/redoc` and `/openapi.json` do not exist in production.
- Render sets `RENDER=true`; the backend then refuses to start unless `ENVIRONMENT=production`.
- `OPENROUTER_API_KEY` must not be set there.
- Production installs backend/requirements.txt; tests need backend/requirements-dev.txt.
- Every page shows a notice that the output is AI-generated and not fact-checked, and that the verdicts are independent and never combined.
- Creating cloud services, production migrations, importing a run and deploying each need separate human approval.

**Live provider verification (ADR-007), completed:**
- Stage A passed on 25 December 2026: three successful real judge calls, using hand-written sample arguments. It does not show that live advocates or a full seven-agent run work.
- Stage B is a full seven-agent live run. The first live execution (25 December 2026, concurrent) ended INCOMPLETE: ADV-02 and ADV-04 succeeded, ADV-01 and ADV-03 received HTTP 402, and no judge started. Nothing was retried.
- Root cause: the advocates were called concurrently, and OpenRouter reserves credit for requests in flight, so it rejected two of them as exceeding the available credits.
- The Stage B script therefore calls one agent at a time (`MAX_CONCURRENT = 1`, passed to the orchestrator as `max_concurrent`). Local execution also uses one. A sequential run does not show that concurrent live calls work.
- The latest dry run passed: seven mocked calls, no live calls. The script runs in dry-run mode by default and needs Docker.
- **The fresh sequential Stage B run completed on 25 December 2026** (run `ff607469-4ca4-41fc-aea5-0d06e934f727`): 7 of 7 calls returned HTTP 200, and all four advocates and three judges completed, with a maximum concurrency of one. Total reported cost: $0.01244476. The incomplete run was not resumed; there is no recovery mode.
- **Reviewer's decision** (docs/verification/STAGE_B_LIVE_HUMAN_REVIEW.md): technical execution is ACCEPTED. Substantive content quality is **NOT ACCEPTED AS VALIDATED**: material factual, chronology and structural defects remain, and the automated checks detected none of them.
- The three verdicts of that run are independent historical outputs. Do not regenerate, overwrite or combine them, or present them as a final human judgment.
- The corrective work in section 10 of that report is recommended only. None of it has been approved or started.
- Any further live run needs separate human authorisation.

Judge agents (complete):
- Judge profiles, prompts and output schema: backend/app/agents/judge_profiles.py, judge_prompts.py, judge_schemas.py.
- `execute_attempt` in backend/app/agents/executor.py is shared by both roles, and `TribunalJudgeStage` (backend/app/orchestration/tribunal_judges.py) is the real `JudgeStage`. The three user messages are byte-identical; a judge's input is built only from the four advocate arguments; a retry copies the stored snapshot.
- In judge input, `<` and `>` in the data blocks are JSON-escaped, so advocate text cannot close its block. The decoded text is exact.
- A stored advocate argument that fails validation, or a missing judge profile, is a `JudgeSetupError`.

Human-approved orchestration decisions:
- One process-wide semaphore of four provider executions by default. The Stage B script and local execution override it with one.
- An unset access code means 401 for every protected request.
- Missing and null notes are equal for idempotency; "" is distinct.
- With DATABASE_URL set, a failed reconciliation sweep stops startup; without it, the sweep is skipped.
- Dispatch failure is PENDING to FAILED / INTERNAL_ERROR.
- SETUP_FAILED is a run-level reason in RUN_STATUS_CHANGED only, never an execution error code.
- Audit API: an allow-listed projection of `input_snapshot`. `system_message`, `user_message` and `raw_output` are never returned; they stay in the database (API_CONTRACT sections 7.6 and 15.4).
- Judge-stage setup failure: savepoint rollback, advocates stay COMPLETED, run INCOMPLETE with SETUP_FAILED (API_CONTRACT section 8.2). Only `JudgeSetupError` counts as a setup failure; every other exception, including any database error, propagates and follows API_CONTRACT section 8.3. Its log line names the run, the judge and a fixed category, never argument text.

Tests:
- Python suite without the untracked tests/test_chronology.py: 1302 passed, no failures, none skipped, warnings treated as errors. Provider tests use mocks. That file adds 518 tests, so a full local run reports 1820.
- Local execution: 32 of those tests (tests/test_local_execution.py), and 8 for the execution lock (tests/test_execution_lock.py, PostgreSQL only).
- Production settings, database TLS, wrong access codes: 43 of those tests (tests/test_production.py).
- Frontend: 46 tests (`npm test` in frontend/). `npm run build` also checks the types.
- tests/conftest.py shuts out the developer's `.env` file and environment before any test module is imported. Keep it that way; the application itself still reads `.env`.
- Stage B: 278 of those tests are specific to the Stage B script.
- PostgreSQL: 257 of those tests ran against local PostgreSQL 17.12 (disposable Docker container). They skip when `docker` is unavailable or not on PATH, and the run still succeeds, so always check for zero skipped.
- The run row lock must be taken before an attempt's result is written; taking it later deadlocks. The `finishing_together` tests fail if the locks are removed.

Known limitations:
- Repeated manual START (J6): if a stored advocate argument is permanently unusable, every START of a judge fails with HTTP 500. No attempt is created, so the two-attempt limit never applies and the request can be repeated indefinitely. State is unchanged and the advocates' results are kept; only a new run helps. No policy has been decided.
- Local execution is loopback-only and must never be enabled on a public server.
- The execution lock needs a direct or session-mode PostgreSQL connection, not a transaction-mode pooler.
- A provider request already in flight when the lock's connection is lost cannot be cancelled immediately; it ends with its answer or its timeout. If another backend takes the lock meanwhile, one of its calls can overlap that request. No further call is made without the lock.
- An unexpected error while judge attempts are created ends the last advocate as INTERNAL_ERROR and its result is lost (API_CONTRACT section 8.3).

The only live OpenRouter calls made are the three of Stage A, the four of the incomplete Stage B run, the seven of the sequential Stage B run and the seven of the first local application run. No deployment has been made. Not verified: the factual quality of agent output; that concurrent live calls work (the only concurrent attempt was partly refused); Supabase or production database connectivity; deployment.

Not implemented in the frontend: the notes field.

Chronology: backend/app/agents/chronology.py and tests/test_chronology.py are untracked and not connected to any agent. Do not integrate or expand them without approval.

Routes that start agent work (POST run and retry): registered only for local execution, as above, or when a test gives `create_app` a judge stage. Do not enable them in production or on any server: that needs separate human approval. Approval of local execution is not approval of a real run.

Preserved live evidence, outside the repository. Do not delete or change either folder:
- Sequential Stage B run (completed): `C:\Users\DELL\Documents\Tribunal-Stage-B-Sequential`. The report lists the SHA-256 hashes of its 12 files.
- Earlier concurrent Stage B run (incomplete): `C:\Users\DELL\Documents\Tribunal-Stage-B-20261225`.

Next: human review of the deployment preparation, a human review of the content of the first local run, and a decision on the corrective work recommended in the Stage B report.
