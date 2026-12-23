# THE TRIBUNAL — ARCHITECTURE DECISIONS

**Project ID:** TRB-JS-001
**Version:** 1.1
**Date:** 20 December 2026
**Status:** Adopted defaults, subject to implementation verification. ADR-008 to ADR-012 were approved by the project owner (Milestone 1); final human review of the corrected documents is pending.

## ADR-001: LLM Provider

**Decision:** Use OpenRouter as the LLM API gateway.

**Reason:**
- Provides a unified API for accessing multiple model providers.
- Supports an OpenAI-compatible chat completions interface.
- Allows the application to change models through configuration instead of rewriting the integration.

**Implementation requirements:**
- Store the API key in `OPENROUTER_API_KEY`.
- Never expose the key in frontend code.
- Keep provider calls inside the backend adapter.
- Record the requested model and provider metadata when available.
- Apply request timeouts and controlled retry behaviour. The per-request timeout is `TRIBUNAL_AGENT_TIMEOUT_SECONDS` (backend environment variable, default 120 seconds); expiry produces the TIMED_OUT status.

## ADR-002: Primary Model

**Decision:** Use `qwen/qwen4-35b-a3b` as the initial model for all seven agents.

**Reason:**
- Supports structured JSON outputs.
- Provides a large context window.
- Has a comparatively low listed token price.
- Is available through OpenRouter.

**Implementation requirements:**
- Use separate API calls for every agent.
- Give every agent its own role-specific system instructions.
- Do not share conversation history between judges.
- Use JSON Schema structured outputs where the selected provider endpoint supports them.
- Set provider routing to require supported parameters.
- Validate all responses locally using Pydantic.
- Store the model identifier and usage metadata where available.

**Important:** A successful JSON response does not prove that the argument is factually correct. Output validation must also check required fields, permitted verdict labels and evidence-scope instructions.

No automatic model fallback will be implemented initially. A fallback model must be separately tested before adoption.

## ADR-003: Database

**Decision:** Use Supabase PostgreSQL.

**Reason:**
- Provides a managed PostgreSQL database.
- Supports persistent storage outside the backend service filesystem.
- The Free plan is sufficient for the expected size of this academic project.

**Implementation requirements:**
- Use a server-side database connection.
- Keep the connection URL in `DATABASE_URL`.
- Use SQLAlchemy for database access.
- Use Alembic for schema migrations.
- Store structured agent outputs as JSON/JSONB where appropriate.
- Never store database credentials in source control.
- Use synchronous SQLAlchemy with the Psycopg driver (see ADR-012).
- Persist full reconstructable input snapshots per ADR-011.
- The initial migration creates exactly three tables with the keys, constraints and indexes defined in `specification/API_CONTRACT.md` §15.

**Initial data entities:**
- `case_runs`: one record for each Tribunal proceeding.
- `agent_executions`: one record for each agent execution and retry.
- `audit_events`: chronological records of important workflow events.

## ADR-004: Hosting

**Decision:** Use Render for both frontend static hosting and backend API hosting.

**Frontend:**
- Render Static Site.
- Build the React application using Vite.
- Publish the generated `dist` directory.

**Backend:**
- Render Web Service.
- Deploy the FastAPI application.
- Configure the Python build and Uvicorn start commands.
- Use environment variables for secrets and deployment configuration.

**Limitations and mitigations:**
- Free backend services can spin down after inactivity.
- The filesystem is ephemeral.
- Use Supabase for persistent data.
- The frontend should poll execution status during proceedings.
- Wake the backend and verify its health before the final demonstration.

## ADR-005: Long-Running Execution

**Decision:** Use a run-ID-based execution workflow with status polling.

**Workflow:**
1. Create a run record.
2. Return the run ID to the frontend.
3. Execute four independent advocate calls.
4. Validate and persist each advocate result.
5. Start the judges only after all four advocate outputs are valid.
6. Execute three separate judge calls.
7. Validate and persist each judicial result.
8. Mark the proceeding complete only when the required execution stages have finished.

**Failure handling:**
- Preserve all completed outputs.
- Record failed, timed-out and invalid executions.
- Keep retries as separate execution records.
- Do not convert failed executions into verdicts.
- If a process restart interrupts a run, record the interruption and preserve completed records.

FastAPI background execution may be used for the initial deployment. The application must not assume that an in-memory background task survives a service restart.

The detailed failure, retry and interruption behaviour is governed by ADR-008 and ADR-009.

## ADR-006: Implementation Stack

| Layer | Technology |
|---|---|
| Frontend | React |
| Frontend tooling | Vite |
| Frontend language | TypeScript |
| Backend | FastAPI |
| Backend language | Python 3.12 |
| LLM integration | OpenRouter API |
| Primary model | Qwen4 35B A3B |
| Validation | Pydantic |
| Database | PostgreSQL |
| ORM | SQLAlchemy |
| Migrations | Alembic |
| Frontend hosting | Render Static Site |
| Backend hosting | Render Web Service |

Avoid adding LangChain, LangGraph, message queues or additional infrastructure unless an actual requirement justifies them. The first implementation should keep the orchestration transparent and testable.

## ADR-007: Verification Before Adoption

The proposed stack is subject to the following verification:

1. One real OpenRouter API request succeeds.
2. The selected model endpoint returns a valid structured response.
3. Pydantic validation accepts a valid advocate output.
4. Pydantic validation accepts a valid judge output.
5. The database can save and retrieve a run and agent execution.
6. A failed agent execution is preserved correctly.
7. Three judges receive isolated inputs.
8. The application can be deployed and accessed through a public URL.

If a decision fails verification, document the issue and revise the decision before expanding implementation.

## ADR-008: Failure Handling and Retry Policy

**Decision:** Two-attempt maximum per agent per run, with stage-specific failure consequences.

**Rules:**
- Each agent receives one initial execution and a maximum of one retry per run.
- Retry is permitted only when the previous attempt ended in FAILED, TIMED_OUT or INVALID_OUTPUT. A COMPLETED execution is never retried.
- Every attempt creates a new `agent_executions` record. Earlier attempts are never overwritten or deleted.
- Automatic execution never retries. When the advocate stage settles with an unsuccessful advocate, the run becomes INCOMPLETE and no judge starts; advocate failure always blocks judicial execution until all four arguments are valid. All successful advocate results and every attempt record are preserved. Judges must never proceed with only three advocate arguments.
- When the judge stage settles with an unsuccessful judge, the run becomes INCOMPLETE, the other judges' results are preserved, and the failed judge's verdict is never invented or substituted.
- An accepted retry returns the run to ADVOCATES_RUNNING or JUDGES_RUNNING. After two attempts for an agent no additional attempt is permitted within that run.
- The retry endpoint is also the only way to start an agent that has no attempt record after an interruption (attempt 1; no retry consumed).
- A judge retry must use its original input package (same canonical charge sheet, same four validated advocate arguments, same evidence rules, same judge-specific profile and instructions) in an isolated context.
- Advocate retries are permitted only before judicial proceedings begin. A completed advocate argument cannot be changed after judges have consumed it; changing it requires a new Tribunal run.
- Judge retries are permitted independently while the retry limit remains.
- A retry never shares another agent's conversation history.
- A retry within the permitted limit stays within the same run and retains the original run ID.
- If the attempt limit is exhausted, the execution remains unsuccessful, the run stays INCOMPLETE (or INTERRUPTED) and a new run is required.

**Reason:** Failures must stay honest and auditable; judicial inputs must never change mid-deliberation; the judge stage must always see exactly four validated advocate arguments.

## ADR-009: Run-Level State Model and Interruption Handling

**Decision:** Introduce seven run-level states: CREATED, ADVOCATES_RUNNING, JUDGES_RUNNING, COMPLETED, INCOMPLETE, FAILED, INTERRUPTED.

**Transitions:**
- Normal workflow: CREATED → ADVOCATES_RUNNING → JUDGES_RUNNING → COMPLETED.
- Advocate stage settles with an unsuccessful advocate → INCOMPLETE; no judges start.
- Judge stage settles with an unsuccessful judge → INCOMPLETE; successful judge results remain available.
- All four advocates complete but a judge input package cannot be built → INCOMPLETE; the advocates keep their results and the judges can be started by the user (`specification/API_CONTRACT.md` §8.2).
- Unrecoverable setup failure before execution → FAILED.
- Backend restart with an unfinished run → INTERRUPTED.
- INCOMPLETE or INTERRUPTED runs are resumed only through an eligible retry, which changes the run status to ADVOCATES_RUNNING (advocate agent) or JUDGES_RUNNING (judge agent). The settlement rule and transition table are in `specification/API_CONTRACT.md` §8.
- COMPLETED means all four advocates and all three judges completed successfully and passed validation.
- FAILED is reserved for unrecoverable run setup failures before any agent attempt exists.
- INTERRUPTED is reserved for unfinished proceedings interrupted by backend process termination or restart.

`INCOMPLETE` is a settled run state: automatic execution has stopped because required agent output is unsuccessful, or because the judge stage could not be set up. An INCOMPLETE run may still have an eligible manual retry; after two attempts for every unsuccessful agent it remains INCOMPLETE permanently and requires a new run. An INCOMPLETE run is never reclassified as INTERRUPTED.

**Per-agent statuses:** keep the existing six tokens (PENDING, RUNNING, COMPLETED, FAILED, TIMED_OUT, INVALID_OUTPUT). Do not add INTERRUPTED to the agent status enum.

**Startup reconciliation:**
- On backend startup, before accepting requests, inspect all runs in CREATED, ADVOCATES_RUNNING and JUDGES_RUNNING, including CREATED runs that have no agent execution record. The deployment runs one backend instance, so every unfinished run and non-terminal attempt belongs to the previous process.
- For unfinished executions from an earlier process: PENDING attempts and RUNNING attempts are marked FAILED with the structured error code PROCESS_INTERRUPTED.
- Preserve all existing completed outputs and original attempt records (terminal attempts are never modified).
- Do not automatically replay an agent call.
- Set affected unfinished runs to INTERRUPTED and record audit events describing the interruption.
- Settled INCOMPLETE runs are not incorrectly classified as INTERRUPTED.
- Ensure no run remains indefinitely stuck in an active state (CREATED, ADVOCATES_RUNNING or JUDGES_RUNNING) after reconciliation.
- Dispatch failure after commit: a committed run whose orchestration cannot start (no agent record) is set to FAILED with a safe audit event; a committed PENDING attempt whose dispatch fails is set to FAILED (INTERNAL_ERROR) and the run settlement rule is applied. No run stays CREATED and no attempt stays PENDING indefinitely.
- Permit recovery only through the retry endpoint within the two-attempt limit: agents with an interrupted attempt receive attempt 2; agents with no attempt record are started as attempt 1. Never mark an interrupted run as completed.

Full transition tables and the reconciliation mechanism are specified in `specification/API_CONTRACT.md` and `specification/ARCHITECTURE.md` §9.

## ADR-010: Public Access Protection

**Decision:** Protect the deployed application with a shared access code and a daily run limit. No user accounts or full authentication system.

**Access code:**
- Backend environment variable: `TRIBUNAL_ACCESS_CODE`.
- The user enters the code through the application interface.
- The code is sent over HTTPS in the `X-Tribunal-Access-Code` request header.
- It is validated on the backend with a secure (constant-time) comparison.
- Missing or invalid code → HTTP 401 unauthorized response.
- The code is never embedded in the frontend build, never persisted in localStorage or sessionStorage, and never stored, logged or included in audit records or responses.
- The frontend keeps the code in memory only.

**Daily run limit:**
- Maximum three new Tribunal runs per UTC calendar day per deployment.
- Enforced on the backend, not just in the UI. HTTP 429 when exceeded.
- Retries do not count as new runs.
- This is a configurable safeguard (environment variable `TRIBUNAL_DAILY_RUN_LIMIT`, default 3).

**Idempotency and atomic quota:**
- `POST /api/cases/TRB-JS-001/run` processes: access code → body validation → existing `Idempotency-Key` → daily quota → run creation.
- The same key with the same body returns the existing run (HTTP 200) without consuming quota; the same key with a different body returns IDEMPOTENCY_CONFLICT (409).
- The idempotency lookup, quota count and run insert execute in one PostgreSQL transaction guarded by `pg_advisory_xact_lock`, so concurrent requests can never exceed the limit or create duplicates (`specification/API_CONTRACT.md` §5.2).

**Official case integrity:**
- The six official charge-sheet fields are an immutable server-side constant; submitted values must match exactly or the request is rejected with HTTP 422. The optional `notes` field is stored for audit as untrusted data, is never given to any agent, is retained permanently and is visible to every holder of the shared access code through the protected run and audit endpoints; the UI warns users not to enter sensitive personal or private information.

**Reason:** The repository and deployment are public; the limit and access code deter unbounded spend on the paid provider without building account infrastructure outside the agreed scope.

## ADR-011: Audit Input Snapshots

**Decision:** Persist enough information per agent attempt to reconstruct exactly what each agent received and returned.

**Persist for every attempt:**
- Original charge-sheet snapshot.
- Evidence rules as supplied.
- Agent identity and role instructions (profile reference).
- Prompt version.
- Exact rendered system and user input messages.
- The JSON output schema supplied to the provider.
- Provider and model identifiers.
- Raw provider response.
- Validated structured output.
- Input and output hashes where practical.
- Execution timestamps, statuses and error information (structured error code and safe message only).

Snapshots are stored in PostgreSQL using JSONB or appropriate text fields. The table designs are defined in `specification/API_CONTRACT.md`.

The snapshot is written when the attempt's PENDING record is created. The protected audit API exposes redacted input snapshots, built from an allow-list that omits the rendered system and user messages, and validated outputs. It never exposes those messages, raw provider output or credentials.

**Never** store API keys, access codes or credentials in these snapshots.

**Reason:** The audit trail must be able to reconstruct every agent interaction (AGENT_PROTOCOL.md §14) without relying on volatile logs.

## ADR-012: Concurrency and Database Driver

**Decision:** Execute advocates and judges concurrently under bounded concurrency, with synchronous SQLAlchemy and the Psycopg driver.

**Concurrency rules:**
- Execute the four advocates concurrently; validate each output independently; proceed to the judge stage only after all four outputs are valid.
- Execute the three judges concurrently; each judge receives an independently constructed input package.
- No shared mutable context or conversation history between judges.
- Preserve independent execution and audit records.

**Data access:**
- Synchronous SQLAlchemy with Psycopg (ADR-003 database).
- Keep database access and provider-call execution appropriately separated: provider calls run concurrently under a bounded semaphore; database sessions are opened per unit of work rather than held across long provider waits.
- Bounded concurrency applies to the independent agent calls.

**Reason:** Concurrency shortens runs without violating isolation, provided packages are constructed independently; the synchronous driver keeps the orchestration transparent and testable, consistent with ADR-006's minimal-infrastructure rule.

---

**End of Architecture Decisions**