# THE TRIBUNAL — PROJECT CONTEXT

**Repository:** `agentic_proj`
**Case ID:** TRB-JS-001
**Project status:** Documentation baseline (Milestone 1) revised after the final documentation review; pending human owner review; implementation in progress (backend with advocates, judges and run orchestration; see section 14)
**Last updated:** 23 December 2026 (progress: judge agents)

---

## 1. Project Objective

Build a web application called THE TRIBUNAL.

The application takes a real historical decision from the HBO television series *Game of Thrones* and presents it to seven language-model agents.

Four advocates argue opposing sides. Three independent judges evaluate the arguments and issue separate reasoned verdicts.

The system must never combine the three verdicts. The final judgment remains with the human user.

## 2. Official Case

**Case ID:** TRB-JS-001

**Defendant:** Jon Snow (Aegon Targaryen)

**Deceased:** Daenerys Targaryen

**Decision:** Jon Snow intentionally stabbed Daenerys in the throne room after the fall of King's Landing.

**Question:** Was Jon Snow justified in killing Daenerys, based on what he knew at that moment and what he could sensibly expect to happen next?

**Allowed verdicts:**
- JUSTIFIED
- NOT JUSTIFIED

**Evidence boundary:** HBO television series through Season 8, Episode 6.

The case id, defendant, deceased, decision, question and evidence boundary are immutable server-side values; submitted values must match exactly (HTTP 422 otherwise). The optional `notes` field is kept for audit only, as untrusted data; it is never given to an agent, is retained permanently and is readable by every holder of the shared access code, so the UI warns users not to enter sensitive personal information.

Real-world criminal law is excluded.

## 3. Seven-Agent Structure

### Defence Advocates

1. Jon Snow — The reluctant protector.
2. Tyrion Lannister — The strategist who weighs outcomes.

### Prosecution Advocates

3. Daenerys Targaryen — The betrayed queen.
4. Grey Worm — The soldier who demands justice.

### Independent Judges

5. JUD-01 Judge A — Duty and Right (Kant-inspired).
6. JUD-02 Judge B — Harm and Liberty (Mill-inspired).
7. JUD-03 Judge C — Power and Responsibility (Arendt-inspired).

Advocates are ADV-01 Jon Snow, ADV-02 Tyrion Lannister, ADV-03 Daenerys Targaryen and ADV-04 Grey Worm.

The judges use the specified philosophical principles as working frameworks. They must not claim to represent the actual opinions of these philosophers.

## 4. Agent Execution Protocol

### Advocate stage

- Execute all four advocates separately.
- Give every advocate the same official charge sheet.
- Preserve their individual profiles and assigned perspectives.
- Do not allow one advocate to see another advocate's private output during generation.

### Judge stage

- Each judge receives the charge sheet and all four completed advocate arguments.
- Execute judges independently.
- Never provide one judge with another judge's verdict or reasoning.
- Never average, merge or automatically select a winning verdict.
- Each judge is a separate model call with its own context; automated tests inspect the actual judge input packages.

### Run states and retry

- Run states: CREATED, ADVOCATES_RUNNING, JUDGES_RUNNING, COMPLETED, INCOMPLETE, FAILED, INTERRUPTED.
- Agent statuses: PENDING, RUNNING, COMPLETED, FAILED, TIMED_OUT, INVALID_OUTPUT.
- Maximum two attempts per agent per run; every attempt has its own `agent_executions` record. Retry is allowed only for FAILED, TIMED_OUT or INVALID_OUTPUT attempts while the run is INCOMPLETE or INTERRUPTED.
- INCOMPLETE is settled: automatic execution has stopped because required agent output is unsuccessful; an eligible retry may still exist. An accepted retry returns the run to a running state.
- Advocate failure blocks the judges. Judge failure preserves the other judges' results.
- On backend restart, unfinished runs become INTERRUPTED and abandoned attempts FAILED (PROCESS_INTERRUPTED); nothing is replayed automatically. Recovery is through the retry endpoint.

### Required advocate output

1. Position.
2. Three supporting arguments.
3. Strongest opposing point and response.
4. One meaningful doubt.
5. Closing statement of no more than 120 words.

### Required judge output

1. Verdict: JUSTIFIED or NOT JUSTIFIED.
2. Main principle.
3. At least two fact-based reasons.
4. Strongest objection and response.
5. Doubt that could change the verdict.

## 5. Evidence and Reasoning Rules

Only the agreed charge-sheet facts and the HBO television series are permitted evidence.

- Predictions must be clearly labelled.
- Predictions must identify their supporting facts.
- Separate observed events from assumptions about the future.
- Do not use novels, interviews, fan theories or modern criminal law.
- Consider both Daenerys's earlier achievements and later actions.
- Do not use hindsight or events after the decision to judge Jon.
- Do not invent evidence or quotations.

## 6. Important Questions

Every agent must respect the six central issues:

1. Urgency.
2. Necessity.
3. Authority.
4. Motive.
5. Proportion.
6. Responsibility.

## 7. Engineering Requirements

- The application must execute seven distinct agent roles.
- Each agent must have its own explicit instructions.
- The backend must orchestrate the workflow.
- Outputs must follow validated structured formats.
- Judges must have strict information isolation.
- Failed executions must be represented as failures.
- Never substitute default or fabricated verdicts.
- The application must preserve the separate verdicts.
- Users must be able to understand what happened during a run.
- The human user retains final authority.

## 8. User Interface Principles

The application should have a professional, distinctive courtroom-inspired visual identity.

The interface must provide:

- Clear case information.
- An understandable submission and execution workflow.
- Visibility into advocate and judge execution states.
- Separate presentation of all four arguments.
- Three clearly separated verdicts.
- Visible errors and incomplete executions.
- Access to previous runs and audit information where supported.

Design decisions must prioritize clarity and usability over decoration.

## 9. Technology Direction

Adopted architecture (recorded in `specification/DECISIONS.md`, ADR-001 to ADR-012; the API contract is `specification/API_CONTRACT.md`):

- Frontend: React with Vite and TypeScript. The access code is held in memory only and sent in `X-Tribunal-Access-Code`.
- Backend: Python 3.12 with FastAPI.
- Language model access: OpenRouter (`OPENROUTER_API_KEY`), initial model `qwen/qwen4-35b-a3b` for all seven agents, subject to the verification checklist in ADR-007.
- Validation: Pydantic.
- Persistence: Supabase PostgreSQL, with SQLAlchemy (synchronous, Psycopg driver) and Alembic migrations. Initial tables: `case_runs`, `agent_executions`, `audit_events`.
- Provider requests time out after `TRIBUNAL_AGENT_TIMEOUT_SECONDS` (default 120), producing TIMED_OUT.
- Access protection: shared access code (`TRIBUNAL_ACCESS_CODE`), idempotent run creation and at most three new runs per UTC day, enforced atomically in PostgreSQL.
- Hosting: Render Static Site (frontend) and Render Web Service (backend).
- Source control: Git and public GitHub.
- Coding agent: OpenCode.

These choices are adopted defaults and must be verified through the ADR-007 checklist before and during implementation. The architecture baseline is approved subject to actual implementation verification.

## 10. Development Environment

- Operating system: Windows.
- Editor: Visual Studio Code.
- Python interpreter: 3.12.10.
- Virtual environment: `.venv`.
- Git: 2.56.1.windows.2.
- Node.js: 26.13.1.
- npm: 11.20.0.

Python dependencies must be installed inside `.venv`.

Secrets and API keys must never be committed.

## 11. Agentic Engineering Workflow

Follow the seven stages:

1. Intent.
2. Specification.
3. Context.
4. Plan.
5. Execution.
6. Verification.
7. Audit trail.

Review the proposed plan before allowing significant implementation work.

Verify agent-generated code against the written specification.

## 12. Git and Audit Rules

- Commit before every OpenCode agent run.
- Every commit message must explain what changed and why.
- Maintain the context file throughout development.
- Document important architecture decisions.
- Preserve agent execution records.
- Record verification results.
- Do not silently replace failed work.
- Keep the repository public.

## 13. Definition of Done

The project is complete only when:

1. Users can submit a charge sheet in the agreed format.
2. Four advocates and three judges execute separately.
3. No judge sees another judge's ruling.
4. Every output follows the required format.
5. Three verdicts are displayed separately.
6. Failures are shown as failures, not verdicts.
7. The application is deployed and accessible.
8. The public repository contains the complete audit trail.

## 14. Current Progress

Completed:
- Python 3.12.10 installed and verified.
- Python virtual environment created and activated.
- pip upgraded.
- Git installed and verified.
- Local Git repository initialised.
- GitHub remote configured.
- `.gitignore` created.
- Initial project directories created.
- Formal project specification (`specification/PROJECT_SPEC.md`).
- Detailed agent protocol (`specification/AGENT_PROTOCOL.md`).
- Interface specification (`specification/UI_SPEC.md`).
- Technical architecture (`specification/ARCHITECTURE.md`).
- Architecture decisions recorded (`specification/DECISIONS.md`, ADR-001 to ADR-012).
- API contract defined (`specification/API_CONTRACT.md`).
- Milestone 1 documentation reconciled and reviewed (committed in 4d6b96e): run states, settlement and retry rules, interruption recovery, dispatch-failure handling, canonical charge-sheet integrity, idempotency, daily quota, audit snapshot, database contract, access-code protection, notes warning and timeout configuration aligned across all seven documents.
- FastAPI backend foundation (committed in bf2d18c).
- PostgreSQL database foundation: SQLAlchemy models and the initial Alembic migration (committed in c053e69).
- Asynchronous OpenRouter provider adapter (committed and pushed in 59034cd).
- Advocate-agent layer (committed and pushed in 2c76e2c): four advocate definitions and profiles, prompt construction, structural output validation, and single-attempt execution with persistence and audit events.
- Advocate prompt version 1.0.0 approved and frozen, digest `sha256:1de553076f9824ade29d35cbfe7584354fb44cdfe6f52121361159298b0d63a7`.

- Run orchestration and lifecycle (committed in 2dd6980): run creation, idempotency, daily quota, bounded advocate dispatch, settlement, user-initiated retries, startup reconciliation, read-only endpoints and error envelopes.
- Approved specification amendments: the audit API returns a redacted projection of the input snapshot (never the rendered prompts or raw output), and a judge-stage setup failure keeps every advocate result and makes the run INCOMPLETE with reason SETUP_FAILED.
- The run creation and retry POST routes are written and tested but intentionally not registered in the deployed app until a live provider check has passed and been approved.

Latest committed checkpoint: e9c040c.

Judge milestone, approved in steps 1 and 2, implemented locally and uncommitted (final cleanup under human review):
- Three judge profiles, prompts and the strict verdict schema. Judge prompt version 1.0.0 approved and frozen, digest `sha256:46a2f52d808b01e733b16990cbf5e6060d1c61e4dc48f76aebbca1b99d0ff884`.
- The real judge stage (`TribunalJudgeStage`), running through the same execution code as the advocates, with isolated inputs and one byte-identical user message.

Tests:
- Full suite: 845 passed, none skipped, warnings treated as errors. Provider tests use mocks.
- PostgreSQL: 145 of those tests ran against local PostgreSQL 17.12 (disposable container).

Not verified:
- Supabase or production database connectivity.
- Live OpenRouter requests and strict provider-schema compatibility (ADR-007). No live call has been made.
- Deployment. Nothing has been deployed.

Known limitations and open questions:
- Repeated manual START (J6): a permanently unusable stored advocate argument makes every START of a judge fail without creating an attempt, so no attempt limit applies. State is unchanged; only a new run helps. No policy has been decided.
- ADR-001 ("controlled retry behaviour") and AGENT_PROTOCOL section 12.5 ("never retries automatically") are worded differently. Unresolved; needs a human decision. The code currently makes no automatic retries.

Pending:
- Human owner review and approval of the revised Milestone 1 documents.
- OpenCode configuration.
- Live provider check, then registration of the run creation and retry routes (each needs separate authorisation).
- React frontend.
- Integration testing of the complete application, deployment and final verification.

**Important:** This file is a maintained project context document. Update it whenever an important project decision, architectural change or development milestone occurs.