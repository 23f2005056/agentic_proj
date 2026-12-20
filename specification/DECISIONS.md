# THE TRIBUNAL — ARCHITECTURE DECISIONS

**Project ID:** TRB-JS-001  
**Version:** 1.0  
**Date:** 20 December 2026  
**Status:** Adopted defaults, subject to implementation verification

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
- Apply request timeouts and controlled retry behaviour.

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

---

**End of Architecture Decisions**