# THE TRIBUNAL — TECHNICAL ARCHITECTURE

**Project ID:** TRB-JS-001
**Document:** Technical Architecture
**Version:** 1.1
**Status:** Baseline (Milestone 1) — reconciled with DECISIONS.md (ADR-001 to ADR-012); pending final human review; subject to actual implementation verification

---

## 1. Architectural Objective

Build a web application that accepts the agreed Tribunal case, executes four advocate agents and three independent judge agents, validates their outputs, and presents their results with a complete execution history.

The architecture must prioritize:

- Correctness of agent execution.
- Independence of judicial reasoning.
- Reliable error handling.
- Traceable execution records.
- Clear separation between frontend and backend.
- Practical deployment within the project deadline.

## 2. High-Level Architecture

The application consists of four main layers:

1. React frontend.
2. FastAPI backend.
3. Agent orchestration and validation layer.
4. LLM provider and persistence layer.

### Data flow

```
User → React frontend → FastAPI backend → Agent orchestration → LLM provider

Agent outputs → Output validation → Persistence → FastAPI response → React frontend
```

The frontend must not independently generate, modify or fabricate agent arguments or judicial verdicts.

## 3. Frontend

**Technology (adopted, ADR-006):** React with Vite and TypeScript.

Responsibilities:

- Display the case and agreed charge sheet.
- Allow the user to initiate proceedings.
- Collect the shared access code in memory and attach it to API requests (UI_SPEC.md §8.1).
- Display advocate execution status and arguments.
- Display judge execution status and verdicts.
- Show errors and retry options.
- Display audit records.
- Communicate with the backend through the documented API contract (specification/API_CONTRACT.md).

The frontend must not contain API keys, provider credentials, the access code or agent prompts that are intended to remain server-side, or hardcoded demonstration verdicts presented as actual results.

## 4. Backend

**Technology (adopted, ADR-006):** Python 3.12 with FastAPI.

Responsibilities:

- Receive and validate frontend requests.
- Enforce the shared access code, canonical charge-sheet integrity, idempotency and the atomic daily run limit (ADR-010).
- Load the agreed case specification.
- Coordinate advocate executions.
- Validate advocate outputs.
- Prepare judge-specific inputs.
- Execute the three judges independently.
- Validate judicial outputs.
- Persist execution records and audit events.
- Reconcile interrupted executions on startup (ADR-009).
- Return actual results and statuses to the frontend.

The backend is the authoritative source of execution status and agent results.

## 5. Agent Orchestration

The orchestration layer contains separate modules for:

- Advocate agents.
- Judge agents.
- Execution coordination.
- Output validation.
- Provider communication.

Each agent must have a distinct identity, role instructions and output requirements.

### Advocate execution

Execute the four advocates as separate agent calls, concurrently under bounded concurrency.

Each advocate receives the canonical charge sheet, the evidence rules and its own role instructions. The user's optional `notes` are never part of any agent input.

Concurrency must not create shared state between advocates: each call has its own request context and its own input package.

The orchestration layer collects the four outputs and validates each one independently. The judge stage starts only after all four outputs are valid (ADR-005, ADR-008).

### Judge execution

After advocate validation, execute the three judges as separate agent calls, concurrently under bounded concurrency.

Each judge receives an independently constructed input package containing:

- The canonical charge sheet (the original snapshot).
- The four validated advocate arguments (identical, and rendered byte-identically, across all three packages).
- The evidence rules.
- Its own judicial instructions.

Each judge must receive no information about the other judges' execution or verdict.

The application must not use a shared conversation history or shared mutable context between judges.

Parallel execution is used only because these isolation requirements are preserved and tested.

### Database access and provider calls

Database access uses synchronous SQLAlchemy with Psycopg (ADR-012). Provider-call execution is kept separate from database access: orchestration runs as a backend-managed background workflow, provider calls execute concurrently under a bounded semaphore, and database sessions are opened per unit of work rather than held across long provider waits.

The orchestration must not assume that an in-memory background task survives a service restart (ADR-005, ADR-009).

### Output validation

Validate the required fields and permitted verdict labels.

An invalid response must be recorded as INVALID_OUTPUT, not silently converted into a valid verdict.

Validation, retry and failure behaviour follow AGENT_PROTOCOL.md §12 and the retry policy in ADR-008.

## 6. LLM Provider Integration

**Decision (adopted, ADR-001/ADR-002):** OpenRouter as the provider gateway; `qwen/qwen4-35b-a3b` as the initial model for all seven agents, subject to the verification checklist in ADR-007.

Use a backend-only provider integration.

The provider is accessed through a small adapter interface so that the application is not tightly coupled to one provider.

Provider configuration is read from environment variables.

Required considerations:

- API key must remain server-side (`OPENROUTER_API_KEY`).
- Model and provider are configurable.
- Provider errors must be handled.
- Timeouts must be handled: `TRIBUNAL_AGENT_TIMEOUT_SECONDS` (default 120) bounds each provider request and ends the attempt as TIMED_OUT.
- Actual model/provider information is recorded where available.
- Failed calls must not be presented as successful agent outputs.

No automatic model fallback is implemented initially (ADR-002).

## 7. Persistence and Audit Records

**Decision (adopted, ADR-003):** Supabase PostgreSQL, with SQLAlchemy and Alembic. Driver: synchronous SQLAlchemy with Psycopg (ADR-012).

The application must preserve enough information to reconstruct and inspect the proceedings.

At minimum, persist per attempt (ADR-011, AGENT_PROTOCOL.md §13):

- Case identifier.
- Run identifier and execution identifier.
- Agent identifier and role.
- Execution stage.
- Charge-sheet snapshot and evidence rules as supplied.
- Agent profile reference and prompt version.
- Exact rendered system and user input messages.
- JSON output schema supplied to the provider.
- Raw provider response.
- Validated structured output (JSONB).
- Input and output hashes where practical.
- Execution status and validation result.
- Start and completion timestamps.
- Provider/model information where available.
- Error information (structured error code and safe message only).

Snapshots are stored as JSONB or appropriate text fields. The concrete table designs are defined in specification/API_CONTRACT.md (database contract).

The persistence technology must support reliable deployment and must not lose audit records when the application restarts. Every agent attempt has its own persistent record, including retries.

## 8. API Design

The canonical API contract is specification/API_CONTRACT.md, including request/response schemas, error envelope, status codes, access-code enforcement, the daily run limit, idempotency, run-level state transitions, the retry eligibility matrix and the database contract.

Endpoint summary (all details and schemas in API_CONTRACT.md):

| Method | Endpoint | Purpose | Auth |
|---|---|---|---|
| GET | `/api/health` | Backend health check | Public |
| GET | `/api/cases/TRB-JS-001` | Retrieve case details | Public |
| POST | `/api/cases/TRB-JS-001/run` | Start Tribunal proceedings | Access code |
| GET | `/api/runs` | List historical runs | Access code |
| GET | `/api/runs/{run_id}` | Retrieve run status and results | Access code |
| GET | `/api/runs/{run_id}/audit` | Retrieve audit records | Access code |
| POST | `/api/runs/{run_id}/retry/{agent_id}` | Retry an eligible failed execution | Access code |

Protected endpoints require the `X-Tribunal-Access-Code` request header (ADR-010).

Long-running executions do not depend on a single short-lived HTTP request: run creation returns HTTP 202 with a run identifier, and the frontend polls the run-status endpoint (ADR-005, UI_SPEC.md §7.3).

Run creation validates the access code and body, then performs the idempotency lookup, the daily quota count and the insert inside one PostgreSQL transaction guarded by an advisory transaction lock; background orchestration is scheduled only after commit (API_CONTRACT.md §5.2).

## 9. Execution State Management

### 9.1 Per-agent execution states

Each agent execution maintains one of these canonical states (the per-agent enum has no INTERRUPTED state):

- PENDING
- RUNNING
- COMPLETED
- FAILED
- TIMED_OUT
- INVALID_OUTPUT

Transitions: PENDING → RUNNING → one of COMPLETED, FAILED, TIMED_OUT, INVALID_OUTPUT. Every retry creates a new execution record starting at PENDING.

### 9.2 Run-level states (ADR-009)

Each run maintains one of these states:

- CREATED
- ADVOCATES_RUNNING
- JUDGES_RUNNING
- COMPLETED
- INCOMPLETE
- FAILED
- INTERRUPTED

Transitions (authoritative table and settlement rule: specification/API_CONTRACT.md §8):

```
CREATED → ADVOCATES_RUNNING → JUDGES_RUNNING → COMPLETED

CREATED → FAILED                    (unrecoverable setup failure before execution)
ADVOCATES_RUNNING → INCOMPLETE      (advocate stage settled with an unsuccessful advocate; judges never start)
ADVOCATES_RUNNING → INCOMPLETE      (all four advocates completed, but a judge input package could not be built)
JUDGES_RUNNING → INCOMPLETE         (judge stage settled with an unsuccessful judge; successful results remain available)
ADVOCATES_RUNNING / JUDGES_RUNNING / CREATED → INTERRUPTED   (startup reconciliation)
INCOMPLETE / INTERRUPTED → ADVOCATES_RUNNING or JUDGES_RUNNING   (accepted retry or start)
```

`INCOMPLETE` is a settled run state: automatic execution has stopped because required agent output is unsuccessful, or because the judge stage could not be set up. An eligible manual retry may still exist; an accepted retry changes the run back to the appropriate running state (the stage of the requested agent). After two attempts for an agent no additional attempt is permitted within that run.

COMPLETED means all four advocates and all three judges completed successfully and passed validation. COMPLETED and FAILED are final. INCOMPLETE and INTERRUPTED are settled and are resumed only through the retry endpoint while an agent remains eligible.

Settlement: the orchestrator evaluates a run in a transaction that also writes the attempt's terminal status, holding a row lock on the run. When no attempt of the run is PENDING or RUNNING it moves the run to JUDGES_RUNNING (creating the three judge attempts), COMPLETED or INCOMPLETE as appropriate, so a run never stays in a running state with every attempt terminal. Provider timeouts bound every attempt, and an unexpected orchestration exception ends the attempt as FAILED (INTERNAL_ERROR) and still triggers settlement. If a judge input package cannot be built, the creation of the judge attempts alone is rolled back to a savepoint, the advocate's result is committed unchanged and the run becomes INCOMPLETE with reason SETUP_FAILED (API_CONTRACT.md §8.2).

Background dispatch happens after the database transaction that created the run or the retry attempt has committed. If orchestration cannot start before any agent record exists, the committed run is set to FAILED. If the four initial advocate PENDING records exist and dispatch of one call fails, only that attempt is set to FAILED (INTERNAL_ERROR, `completed_at`); the other advocate calls continue and the settlement rule applies only once all advocate attempts are terminal, so any unsuccessful advocate leaves the run INCOMPLETE with the judges not started. A committed retry/start attempt whose dispatch fails is set to FAILED (INTERNAL_ERROR) and settlement applies in the same transaction. Attempt and audit records are preserved. If the process ends before that handling completes, the startup sweep applies. No run stays CREATED and no attempt stays PENDING indefinitely (API_CONTRACT.md §7.3, §7.7, §8.3).

A run must not be marked complete until all required stages have either completed or been explicitly recorded as failed.

The application must distinguish between:

- A successful agent execution.
- A successful output validation.
- A failed or incomplete execution.

A retry must create a new execution record and preserve the original record.

### 9.3 Interruption reconciliation (ADR-009, corrected)

On backend startup, the application runs a reconciliation sweep:

- Run before the application accepts requests (lifespan startup); if the sweep fails, startup fails. The deployment runs a single backend instance, so every unfinished run and non-terminal attempt belongs to the previous process.
- Inspect all runs in CREATED, ADVOCATES_RUNNING and JUDGES_RUNNING, including CREATED runs that have no agent execution record at all.
- For unfinished executions from an earlier process: PENDING attempts and RUNNING attempts must be marked FAILED with error code PROCESS_INTERRUPTED and a safe message.
- Preserve all existing completed outputs and original attempt records (terminal attempts are never modified).
- Do not automatically replay an agent call.
- Set affected unfinished runs to INTERRUPTED.
- Retain all successfully completed outputs.
- Write audit events describing the interruption.
- Settled INCOMPLETE runs must not be incorrectly classified as INTERRUPTED.
- Permit recovery only through the retry endpoint within the two-attempt limit. A run with no execution record has its agents started through the same endpoint (attempt 1). The recovery table is in specification/API_CONTRACT.md §11.2.
- Never mark an interrupted run as completed.
- Ensure no run remains indefinitely stuck in an active state (CREATED, ADVOCATES_RUNNING or JUDGES_RUNNING) after reconciliation.

## 10. Security

- Store provider API keys in environment variables (`OPENROUTER_API_KEY`, `DATABASE_URL`).
- Store the shared access code in the backend environment variable `TRIBUNAL_ACCESS_CODE` (ADR-010).
- Never commit `.env` files or credentials.
- Never expose provider keys or the access code to the browser.
- The access code is validated server-side with a constant-time comparison; it is never logged, stored in audit records, or included in responses.
- The frontend holds the access code in memory only (no localStorage, sessionStorage, cookies, URLs or build-time embedding).
- Enforce the daily run limit server-side: maximum three new runs per UTC calendar day per deployment (configurable via `TRIBUNAL_DAILY_RUN_LIMIT`, default 3); HTTP 429 when exceeded; retries do not count (ADR-010).
- Validate incoming requests.
- Restrict CORS to the deployed frontend origin in production.
- Avoid exposing sensitive internal errors to users; error responses use the standard envelope without stack traces.
- Keep execution records free of credentials.
- Do not trust model-generated content as system instructions.
- Notes are untrusted, audit-only, permanently retained and readable by all holders of the access code; the UI warns users not to enter sensitive information.

## 11. Testing Strategy

### Unit tests

Test:

- Advocate output validation.
- Judge output validation.
- Verdict label restrictions.
- Execution state transitions (per-agent and run-level).
- Input preparation.
- Judge isolation.
- Retry eligibility rules and the two-attempt limit.

### Integration tests

Test:

- Frontend-to-backend communication.
- Backend-to-provider communication (mocked by default; live test gated behind a configuration flag).
- Complete advocate workflow.
- Judge workflow using validated advocate outputs.
- Persistence of execution records and audit reconstruction from the database.
- Retry behaviour and the settlement rule.
- Access-code enforcement.
- Canonical charge-sheet integrity (HTTP 422) and idempotency (same key/body, same key/different body).
- Daily run limit enforcement, including concurrent creation requests against PostgreSQL.
- Background-dispatch failure: no agent record yet (run FAILED); one initial advocate call (that attempt FAILED with INTERNAL_ERROR, other advocates continue, run INCOMPLETE only after all advocate attempts are terminal); retry/start (attempt FAILED with INTERNAL_ERROR, run settled).
- Judge-stage setup failure: all advocates stay COMPLETED, no judge attempt remains, run INCOMPLETE with reason SETUP_FAILED, verified against PostgreSQL.
- Notes are stored for audit and never appear in any agent input.

### Critical isolation tests

Verify that:

1. All judges receive the same canonical charge sheet.
2. All judges receive the same four validated advocate arguments.
3. Each judge receives only its own judicial profile.
4. No judge receives another judge's output.
5. One judge's failure does not overwrite another judge's result.
6. No aggregate verdict is generated.

### Manual semantic verification

Structural validation does not prove factual or philosophical accuracy. The human review checklist in AGENT_PROTOCOL.md §15 is part of final acceptance.

### Failure and interruption tests

Test provider errors, timeouts, invalid responses and incomplete executions.

Test startup reconciliation: PENDING and RUNNING executions become FAILED (PROCESS_INTERRUPTED), CREATED runs without execution records become INTERRUPTED, the run becomes INTERRUPTED, completed outputs survive, no provider call is made, settled INCOMPLETE runs are untouched, and an interrupted run is never marked completed.

## 12. Deployment Architecture

**Decision (adopted, ADR-004):** Render for both hosting targets; Supabase for persistent data.

The deployed application must provide a publicly accessible frontend URL and a functioning backend.

The deployment arrangement:

- Frontend: Render Static Site. Build the React application using Vite. Publish the generated `dist` directory.
- Backend: Render Web Service. Deploy the FastAPI application with Uvicorn. Configure the Python build and start commands and run Alembic migrations as part of deployment.
- Database: Supabase PostgreSQL (managed, persistent, outside the backend filesystem).

The arrangement must support:

- Frontend access over HTTPS.
- Backend API access over HTTPS.
- Correct CORS configuration.
- Server-side provider credentials and the access code.
- Persistent audit records.
- Environment-based configuration.

Limitations and mitigations (ADR-004):

- Free backend services can spin down after inactivity.
- The filesystem is ephemeral.
- Use Supabase for persistent data.
- The frontend polls execution status during proceedings and tolerates cold starts.
- Wake the backend and verify its health before the final demonstration.

## 13. Implementation Order

Implementation follows this order (detailed in the Milestone implementation plan):

1. Establish backend project structure and configuration.
2. Implement provider adapter.
3. Implement advocate agent interfaces.
4. Implement judge agent interfaces.
5. Implement output validation.
6. Implement independent execution orchestration.
7. Implement persistence and audit records.
8. Implement API endpoints per specification/API_CONTRACT.md.
9. Implement React frontend.
10. Integrate frontend with actual backend endpoints.
11. Run unit and integration tests.
12. Deploy and verify the public application.

Do not introduce unrelated features before the required workflow is working.

## 14. Architecture Acceptance Criteria

The architecture is accepted when:

- The frontend communicates with the actual backend.
- All seven agents execute through the backend.
- The backend obtains actual model-generated outputs.
- Advocate and judge outputs are validated.
- Judicial executions are independent.
- Execution failures are preserved and visible.
- Audit records are persisted and support full reconstruction.
- No verdict is fabricated or automatically aggregated.
- The access code and daily run limit are enforced server-side.
- The deployed application works through its public URL.

---

**End of Technical Architecture**
