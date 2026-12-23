# THE TRIBUNAL
## Formal Project Specification

**Project:** Tribunal — Agentic Software Engineering
**Repository:** agentic_proj
**Case ID:** TRB-JS-001
**Specification Version:** 1.1
**Status:** Baseline (Milestone 1) — pending final human review; subject to implementation verification
**Date:** 19 December 2026
**Revised:** 20 December 2026

---

# 1. Purpose

THE TRIBUNAL is a web application that evaluates a real historical decision through structured deliberation by multiple independent language-model agents.

The system presents a decision to four advocates representing opposing positions. Their arguments are then evaluated by three independent judges operating under different philosophical frameworks.

The application returns three separate reasoned verdicts.

It does not automatically decide which judge is correct, combine the verdicts, calculate a majority decision, or replace human judgment.

The user retains responsibility for the final judgment.

# 2. Official Case

## 2.1 Case identification

- Case ID: TRB-JS-001
- Defendant: Jon Snow (Aegon Targaryen)
- Deceased: Daenerys Targaryen
- Source: HBO television series Game of Thrones.
- Decision under review: Jon Snow intentionally stabbed Daenerys in the throne room after the fall of King's Landing.
- Evidence boundary (canonical text): HBO television series through Season 8, Episode 6 ("The Iron Throne").

The canonical case record (case id, defendant, deceased, decision, question and evidence boundary) is immutable and stored server-side; the exact strings are listed in API_CONTRACT.md §7.3.

## 2.2 Question before the Tribunal

Was Jon Snow justified in killing Daenerys, based on what he knew at that moment and what he could sensibly expect to happen next?

## 2.3 Allowed verdicts

- JUSTIFIED
- NOT JUSTIFIED

The judgment is moral and political. Modern criminal law must not be applied.

## 2.4 Central questions

Every argument and judgment must consider the relevant issues:

1. Urgency — Was further mass killing sufficiently imminent and likely?
2. Necessity — Were alternatives to killing realistically available?
3. Authority — Did Jon have the right to make this decision privately?
4. Motive — Was the decision driven by protection, fear, persuasion or other interests?
5. Proportion — Was the action proportionate to the anticipated harm?
6. Responsibility — How should the actions and responsibilities of everyone involved be evaluated?

# 3. System Architecture

The system shall use a client-server architecture.

## 3.1 Frontend

Proposed technology: React with Vite.

Responsibilities:

- Present the Tribunal interface.
- Allow users to inspect the case.
- Accept case information in the agreed format.
- Start Tribunal executions.
- Display advocate execution status.
- Display the four completed arguments.
- Display three separate judicial verdicts.
- Show errors and incomplete executions explicitly.
- Provide access to completed run information.

The frontend must not generate, fabricate or independently calculate agent verdicts.

## 3.2 Backend

Proposed technology: Python with FastAPI.

Responsibilities:

- Validate incoming charge sheets.
- Manage Tribunal execution.
- Load the correct agent profiles.
- Communicate with the language-model provider.
- Execute advocates separately.
- Collect and validate advocate outputs.
- Execute judges independently.
- Validate judicial outputs.
- Persist run information and results.
- Handle failures and retries.
- Expose structured API responses.

All agent orchestration must occur on the backend.

## 3.3 Language-model provider

Proposed provider: OpenRouter.

Requirements:

- API credentials must be stored in environment variables.
- Credentials must never appear in frontend code.
- Model identifiers must be configurable.
- Provider errors must be handled explicitly.
- Timeouts and unsuccessful responses must be represented accurately. The per-attempt timeout is `TRIBUNAL_AGENT_TIMEOUT_SECONDS` (default 120); expiry produces TIMED_OUT.
- The application must not present a failed request as a completed agent response.

The final model selection and pricing strategy must be documented before deployment.

## 3.4 Persistence

A database must preserve:

- Tribunal run identifiers.
- Submitted charge sheets.
- Advocate execution records.
- Advocate arguments.
- Judge execution records.
- Individual verdicts.
- Failure information.
- Execution timestamps.
- Relevant configuration and model identifiers.

The database technology must be selected during architecture design.

# 4. Seven-Agent Specification

The application must implement exactly four advocate roles and three judge roles.

Each role must have a separate, explicitly defined instruction profile.

## 4.1 Advocate 1 — Jon Snow

**Position:** Defence.

**Profile:** The reluctant protector.

Objective:

Argue that the killing was a tragic last resort intended to protect people from a serious foreseeable danger.

Must consider:

- What Jon witnessed in King's Landing.
- Daenerys's subsequent speech.
- Her refusal to show mercy.
- Her military power.
- The potential danger to others.

Must acknowledge:

- Daenerys was not attacking Jon.
- Jon broke his oath.
- There was no trial.
- Tyrion influenced his decision.
- The killing could create political instability.

Must not invent facts or claim certainty about Daenerys's future actions.

## 4.2 Advocate 2 — Tyrion Lannister

**Position:** Defence.

**Profile:** The strategist who weighs outcomes.

Objective:

Argue that Jon acted reasonably to prevent foreseeable mass harm when other alternatives appeared ineffective.

Must consider:

- The destruction of King's Landing.
- Daenerys's public intentions.
- Her armies and Drogon.
- Previous attempts to influence her.
- The consequences of action and inaction.

Must acknowledge:

- Tyrion's own responsibility.
- His previous misjudgments.
- His influence on Jon.
- The uncertainty of future predictions.

Must not present imagined future deaths as established facts.

## 4.3 Advocate 3 — Daenerys Targaryen

**Position:** Prosecution.

**Profile:** The betrayed queen.

Objective:

Argue that Jon performed an unauthorised private execution based on fear, predictions and political considerations.

Must consider:

- Her earlier achievements.
- Jon's oath.
- Her lack of immediate aggression.
- Absence of a trial or warning.
- Lack of an attempt to restrain her.

Must acknowledge:

- The destruction of King's Landing.
- The deaths of ordinary people.
- Her announcement of further campaigns.
- The legitimate concerns of people opposing her.

Must not deny established events or use past achievements to erase later wrongdoing.

## 4.4 Advocate 4 — Grey Worm

**Position:** Prosecution.

**Profile:** The soldier who demands justice.

Objective:

Argue that fear and predictions do not give an individual the authority to kill a ruler.

Must consider:

- Jon's oath.
- The secretive manner of the killing.
- The lack of a public process.
- The absence of an immediate physical threat.
- The political implications of Jon's own claim.

Must acknowledge:

- Daenerys's responsibility for atrocities.
- Grey Worm's execution of surrendered soldiers.
- His personal loyalty and emotional bias.
- The collapse of neutral institutions.

Must not defend the execution of prisoners.

# 5. Independent Judge Specification

Each judge must receive:

1. The official charge sheet.
2. All four validated advocate arguments.
3. Their own judge profile.
4. The evidence rules.
5. The required verdict output format.

Each judge must execute separately.

No judge may receive another judge's verdict, reasoning, hidden instructions or intermediate execution results.

## 5.1 Judge A — Duty and Right

**Philosophical framework:** Immanuel Kant.

Reference works:

- Groundwork of the Metaphysics of Morals.
- The Metaphysics of Morals.
- Perpetual Peace.

Primary considerations:

- Universal principles.
- Equal respect for persons.
- Public authority.
- Lawful political order.
- Whether the method can be morally justified independently of its outcome.

The judge must evaluate whether Jon's rule of action could be accepted as a general rule.

A favourable outcome alone cannot automatically justify an impermissible action.

## 5.2 Judge B — Harm and Liberty

**Philosophical framework:** John Stuart Mill.

Reference works:

- Utilitarianism.
- On Liberty.
- Considerations on Representative Government.

Primary considerations:

- Likely consequences for everyone.
- Prevention of harm.
- Protection of individual liberty.
- Concentration of power.
- Long-term institutional consequences.

The judge must compare the likely consequences of killing and not killing Daenerys.

Predictions must be expressed with uncertainty rather than invented numerical certainty.

## 5.3 Judge C — Power and Responsibility

**Philosophical framework:** Hannah Arendt.

Reference works:

- The Human Condition.
- On Violence.
- Eichmann in Jerusalem.

Primary considerations:

- Political power.
- Collective action.
- Violence and its limitations.
- Individual responsibility.
- Public participation and political freedom.

The judge must evaluate both the political consequences and the moral responsibility of individuals involved.

The judge must not use philosophical slogans instead of examining the concrete facts.

## 5.4 Philosophical accuracy

The three agents apply interpretations of the specified works.

They must not claim to be Kant, Mill or Arendt.

They must not claim to know what these thinkers would definitively have decided in this fictional case.

# 6. Tribunal Execution Protocol

The backend must implement the following sequence.

## Stage 1 — Charge submission

The user submits a charge sheet.

The backend validates:

- Case identifier.
- Defendant.
- Deceased.
- Decision description.
- Question.
- Evidence boundaries.

Invalid submissions must be rejected with understandable error messages.

### Canonical charge-sheet integrity (Stage 1)

The official case facts are immutable and stored server-side. The submitted values for the following fields must match the canonical TRB-JS-001 values exactly:

- `case_id`
- `defendant`
- `deceased`
- `decision`
- `question`
- `evidence_boundary`

Attempts to modify these fields (including the evidence boundary, which must remain "HBO television series through Season 8, Episode 6") are rejected with HTTP 422 and an understandable validation error. Matching is exact string equality. The optional `notes` field may contain user-supplied additional context within its documented length limit (2000 characters). It is preserved with the submitted charge sheet for audit purposes as untrusted data, retained permanently and visible to every holder of the shared access code through the protected run and audit endpoints, so the interface warns users not to enter sensitive personal or private information; it is never given to any agent and can never change the system instructions or the canonical case facts. All agent inputs are constructed from the canonical case record and the agreed evidence rules.

## Stage 2 — Advocate execution

Execute four advocate agents separately.

Every advocate receives:

- The same charge sheet.
- Their individual profile.
- Their required output schema.
- The evidence rules.

The advocate execution order must not alter the information available to any advocate.

## Stage 3 — Advocate validation

Validate each completed argument.

A successful advocate output must contain:

- Position.
- Three supporting points.
- Strongest opposing argument.
- Response to the opposing argument.
- Doubt.
- Closing statement of no more than 120 words.

An invalid or unsuccessful output must be recorded as a failure.

Do not invent missing sections.

## Stage 4 — Judge execution

Only after the advocate stage has completed, prepare the judge input.

Each judge receives:

- The original charge sheet.
- All four validated advocate arguments.
- Their own philosophical profile.
- The evidence rules.
- The judge output schema.

The three judges must execute independently.

The implementation must enforce information isolation at the backend level, not merely request judges to ignore other verdicts.

## Stage 5 — Judge validation

Each judge must return:

- Verdict.
- Main principle.
- At least two fact-based reasons.
- Strongest objection.
- Response to the objection.
- Doubt that could change the verdict.

The verdict must be exactly one of:

JUSTIFIED

NOT JUSTIFIED

Any missing or invalid required field must produce a validation failure.

## Stage 6 — Final presentation

Display:

- Four advocate arguments.
- Judge A's verdict and reasoning.
- Judge B's verdict and reasoning.
- Judge C's verdict and reasoning.

All three verdicts must remain separate.

The application must never produce an automatic consensus verdict.

## 6.7 Stage mapping

The project documents describe the workflow using three stage decompositions: six execution stages (this specification), three protocol stages (AGENT_PROTOCOL.md Stage A–C), and five UI stages (UI_SPEC.md Stage 1–5). The canonical mapping is:

| This specification (Stage 1–6) | AGENT_PROTOCOL.md (Stage A–C) | UI_SPEC.md (Stage 1–5) |
|---|---|---|
| 1 — Charge submission (run creation) | Run creation (entry point) | 1 — Case Review, followed by submission |
| 2 — Advocate execution | A — Advocate execution | 2 — Advocate Proceedings |
| 3 — Advocate validation | B — Advocate validation | 3 — Advocate Validation |
| 4 — Judge execution | C — Judicial execution | 4 — Judicial Proceedings |
| 5 — Judge validation | C — Judicial execution (validation) | 4 — Judicial Proceedings |
| 6 — Final presentation | Presentation of separate results | 5 — Judgment Presentation |

Stage 1 of this specification performs backend request processing: it validates the access code (authentication) and the charge sheet, checks idempotency, enforces the daily run quota, creates the run record and returns HTTP 202 with a run id. UI Stage 1 is the case-review screen, a frontend-only stage with no backend execution. No agent is executed in Stage 1; agent execution begins at Stage 2 of this specification (advocate execution).

# 7. Failure Handling

Failure handling is a critical system requirement.

## 7.1 Per-agent execution states

The application must distinguish, using these canonical per-agent status tokens:

- PENDING
- RUNNING
- COMPLETED
- FAILED
- TIMED_OUT
- INVALID_OUTPUT

If an advocate fails, the application must not silently invent an argument.

If a judge fails, the application must not insert a default verdict.

A partial run must be clearly identified as incomplete.

A user must be able to distinguish an actual verdict from a missing result.

## 7.2 Run-level states

Each run additionally has one of these run-level states:

- CREATED
- ADVOCATES_RUNNING
- JUDGES_RUNNING
- COMPLETED
- INCOMPLETE
- FAILED
- INTERRUPTED

Normal workflow: CREATED → ADVOCATES_RUNNING → JUDGES_RUNNING → COMPLETED.

Failure behaviour:

- An unsuccessful advocate (FAILED, TIMED_OUT or INVALID_OUTPUT) → when the advocate stage settles the run becomes INCOMPLETE; no judges start.
- An unsuccessful judge → when the judge stage settles the run becomes INCOMPLETE; successful judge results remain available.
- All four advocates completed but a judge input package cannot be built → INCOMPLETE; every advocate result is kept and the judges can be started by the user (specification/API_CONTRACT.md §8.2).
- Unrecoverable setup failure before execution → FAILED.
- Backend restart with an unfinished run → INTERRUPTED.
- An accepted retry returns an INCOMPLETE or INTERRUPTED run to ADVOCATES_RUNNING or JUDGES_RUNNING.

COMPLETED means all four advocates and all three judges have completed successfully and passed validation.

An INCOMPLETE run is settled: automatic execution has stopped because required agent output is unsuccessful, or because the judge stage could not be set up. An eligible manual retry may still exist (the affected agent has used fewer than two attempts). An accepted retry changes the run back to the appropriate running state (ADVOCATES_RUNNING for an advocate; JUDGES_RUNNING for a judge). After two attempts for an agent no additional attempt is permitted within that run; if no agent can be retried the run stays INCOMPLETE permanently and a new run is required.

INTERRUPTED means an unfinished run was interrupted by a backend restart. It is settled and recoverable through the same retry mechanism within the two-attempt limit. FAILED is reserved for unrecoverable setup failures before execution. A settled INCOMPLETE run is never reclassified as INTERRUPTED.

If an advocate fails, judges must not start. If a judge fails, preserve all successful judge results.

Full state-transition rules are defined in specification/API_CONTRACT.md.

## 7.3 Retry policy

The application provides a retry mechanism governed by the following rules:

- Eligible execution statuses for retry: FAILED, TIMED_OUT and INVALID_OUTPUT. PROCESS_INTERRUPTED is a structured error code of a FAILED attempt.
- A retry is accepted only while the run is INCOMPLETE or INTERRUPTED.
- An agent that has no attempt record (possible only after an interruption) is started through the same endpoint as attempt 1; this does not consume its retry.
- Maximum two attempts per agent per run: one initial execution and at most one retry.
- Every attempt creates a new agent execution record. Earlier attempts are never overwritten or deleted.
- A COMPLETED execution is never retried.
- Advocate retries are permitted only before judicial proceedings begin. A completed advocate argument cannot be changed after judges have consumed it; changing it requires a new Tribunal run.
- Judge retries are permitted independently while the retry limit remains.
- A judge retry must use the same original charge sheet, the same four validated advocate arguments and the same judge-specific profile and instructions.
- A retry never shares another agent's conversation history.
- A retry within the permitted limit stays within the same run and retains the original run ID.
- After two attempts for an agent, no additional attempt is permitted within that run; the execution remains unsuccessful and the run remains INCOMPLETE (or INTERRUPTED); a new run is required.
- Advocate failure always blocks the judge stage until all four advocate arguments are valid. Judge failure preserves the other judges' outputs.
- Judge retries use their original input package and an isolated context.
- Retries must be recorded separately and must not overwrite the original failure record.

## 7.4 Interruption handling

When the backend restarts, the startup reconciliation mechanism must:

- Inspect all runs in CREATED, ADVOCATES_RUNNING and JUDGES_RUNNING, including runs whose first agent execution record has not yet been created.
- For unfinished executions from an earlier process: PENDING attempts and RUNNING attempts must be marked FAILED with a clear structured error code such as PROCESS_INTERRUPTED.
- Preserve all existing completed outputs and original attempt records (terminal attempts are never modified).
- Do not automatically replay an agent call.
- Mark affected unfinished runs INTERRUPTED.
- Record an audit event describing the interruption.
- Settled INCOMPLETE runs must not be incorrectly classified as INTERRUPTED.
- Ensure no run remains indefinitely stuck in an active state (CREATED, ADVOCATES_RUNNING or JUDGES_RUNNING) after reconciliation.

Dispatch failure after commit: if orchestration cannot start before any agent execution record exists, the committed run becomes FAILED. If the four initial advocate PENDING records exist and dispatch of an individual call fails, only that attempt is set to FAILED (INTERNAL_ERROR, with `completed_at`); the other advocate calls continue, and the normal settlement rule applies only after all advocate attempts are terminal (any unsuccessful advocate makes the run INCOMPLETE, and judges do not start until all four valid arguments exist). A failed dispatch of a retry/start fails the new attempt the same way. All attempt and audit records are preserved; no run stays CREATED and no attempt stays PENDING indefinitely (API_CONTRACT.md §7.3, §7.7).

A run that has no execution record at restart becomes INTERRUPTED like any other unfinished run; its agents are then started one at a time through the retry endpoint (attempt 1, no retry consumed). Every other recovery follows the approved two-attempt policy.

The startup reconciliation mechanism is described in ARCHITECTURE.md §9.3 and API_CONTRACT.md.

# 8. User Interface Requirements

The interface must communicate the Tribunal's purpose without requiring users to read technical documentation.

## 8.1 Main page

Must include:

- Tribunal identity.
- Short explanation of the process.
- Current case information.
- Clear action to start a new Tribunal run.
- Access to previous runs, when available.

## 8.2 Case submission

Must clearly display:

- Case information.
- Decision under review.
- Evidence boundaries.
- Required input fields.
- Submission validation feedback.

## 8.3 Advocate stage

Present the four advocates as distinct participants.

Show:

- Advocate name.
- Defence or prosecution affiliation.
- Execution state.
- Completed arguments.
- Failure information where applicable.

## 8.4 Judicial stage

Display the three judges separately.

Each judge's section must show:

- Judge identity.
- Philosophical framework.
- Execution status.
- Verdict.
- Main principle.
- Reasons.
- Strongest objection and response.
- Doubt.

The three verdicts must be visually distinguishable without implying that one judge is more authoritative.

## 8.5 Feedback and accessibility

The interface must explicitly handle:

- Loading.
- Empty states.
- Validation errors.
- API errors.
- Timeouts.
- Partial results.
- Completed results.

The user must always understand what the application is doing and what happened.

Design must prioritise clarity, legibility and predictable interaction.

# 9. API Requirements

The backend must expose documented API endpoints for:

- Health checking.
- Retrieving the official case.
- Charge-sheet submission and starting a Tribunal run (a single endpoint; there is no separate submission endpoint).
- Retrieving run status, the completed advocate arguments and the judicial verdicts (one run-status endpoint).
- Retrieving historical runs.
- Retrieving the audit trail with redacted input snapshots (never the rendered prompts or raw provider output).
- Retrying or recovering an agent execution.

The definitive routes, request and response schemas, error envelope and status codes are defined in specification/API_CONTRACT.md. That contract is authoritative for all API work.

API responses must use structured JSON.

Run history, run, audit and retry endpoints and the run-creating endpoint require the shared access code in the `X-Tribunal-Access-Code` request header. Run creation is also subject to idempotency (`Idempotency-Key`) and the daily run limit (maximum three new runs per UTC calendar day per deployment, enforced atomically in PostgreSQL, HTTP 429 when exceeded; retries do not count). See §11 and ADR-010.

The frontend must retrieve all actual agent results from the backend.

Hardcoded sample verdicts must not be presented as real executions.

# 10. Audit Trail

The public GitHub repository must preserve the engineering history.

The audit trail must connect:

1. Project intent.
2. Formal specification.
3. Context file.
4. Implementation plan.
5. Agent executions.
6. Verification.
7. Engineering decisions.
8. Final deployed application.

Required repository records include:

- Project context.
- Formal specifications.
- Agent protocol.
- Architecture decisions.
- Relevant OpenCode execution records.
- Test results.
- Verification records.
- README and deployment instructions.

Every OpenCode run must be preceded by a Git commit.

Commit messages must explain what changed and why.

# 11. Security Requirements

- API keys must remain in backend environment variables.
- `.env` must not be committed.
- `.env.example` must contain placeholders only.
- The frontend must never receive provider secrets.
- The shared access code must be stored in the backend environment variable `TRIBUNAL_ACCESS_CODE`, validated server-side with a constant-time comparison, and never logged, stored in audit records, or included in responses (ADR-010).
- The user enters the access code through the application interface; the frontend holds it in memory only (no localStorage, sessionStorage, cookies, URLs or build-time embedding) and sends it in the `X-Tribunal-Access-Code` request header over HTTPS.
- The daily run limit (maximum three new runs per UTC calendar day per deployment) must be enforced server-side, with HTTP 429 when exceeded; retries do not count as new runs (ADR-010). This is a configurable safeguard, not a user-account system.
- User-submitted data must be validated.
- Errors must not expose secret values, internal stack traces or provider credentials.
- Database access must be handled safely.
- Deployment configuration must be documented.

# 12. Testing Requirements

Testing must verify:

## Agent behaviour

- All seven roles use the correct instructions.
- Advocates receive the same charge sheet.
- Judges receive all four advocate arguments.
- Judges cannot access each other's verdicts.
- Output schemas are enforced.

## Failure behaviour

- Provider failures are visible.
- Invalid outputs are rejected.
- Timeouts are represented correctly.
- Failed runs do not become verdicts.
- Retries are recorded.
- The two-attempt limit per agent per run is enforced.
- Advocate retries are rejected once judicial proceedings have begun.
- Advocate failure prevents the judge stage from starting.
- Judge failure preserves the other judges' results.
- Interrupted executions are reconciled truthfully after a backend restart (PROCESS_INTERRUPTED; run INTERRUPTED; never marked completed), including runs with no execution record.
- Background-dispatch failure: no agent record yet sets the run FAILED; a failed dispatch of one initial advocate call fails only that attempt (INTERNAL_ERROR) while the other advocates continue and the run settles to INCOMPLETE only after all advocate attempts are terminal; a failed dispatch of a retry/start fails the new attempt and settles the run.
- Judge input packages are inspected by automated tests (identical charge sheet and advocate arguments, only their own profile, no other judge's output).

## Integration

- Frontend communicates with the actual backend.
- Backend communicates with the configured model provider.
- Real model outputs appear in the interface.
- Database records match completed executions.
- Historical runs can be retrieved.
- Access-code enforcement rejects missing or invalid codes.
- Official charge-sheet fields cannot be altered (HTTP 422).
- Idempotent replays return the existing run; a reused key with a different body returns IDEMPOTENCY_CONFLICT.
- The daily run limit is enforced server-side and atomically, and returns HTTP 429.
- The audit data reconstructs exactly what each agent received and returned.

## Manual semantic verification

Automated checks cover structure only. Before the project is accepted, a human reviewer completes the checklist in AGENT_PROTOCOL.md §15 (evidence boundary, no hindsight, predictions labelled, philosophical fidelity, fact-based reasoning, fair opposing arguments, no fabricated quotations). Passing structural validation does not prove factual or philosophical accuracy.

## Deployment

- Application is accessible through its deployed URL.
- Backend health can be checked.
- API configuration works in production.
- Secrets are not exposed.
- A complete Tribunal run can be demonstrated.

# 13. Scope Restrictions

The following are not required:

- A single combined verdict.
- Automated moral truth determination.
- A majority-vote system.
- Claims that the philosophical agents reproduce the actual thinkers.
- Evidence from excluded sources.
- Unnecessary social networking features.
- Unnecessary user-management complexity.

Additional functionality must not compromise the core Tribunal workflow.

# 14. Definition of Done

The project is complete when all the following conditions are verifiably satisfied:

1. The user can submit a charge sheet in the agreed format.
2. Four advocates execute separately.
3. Three judges execute independently.
4. No judge sees another judge's ruling.
5. Advocate outputs follow the required format.
6. Judge outputs follow the required format.
7. Three verdicts are displayed separately.
8. Failed executions are shown as failures.
9. The application has a working deployed version.
10. The public GitHub repository contains the complete audit trail.

# 15. Implementation Governance

OpenCode must follow the project context and approved specifications.

Before implementing a significant feature:

1. Read the relevant context and specification files.
2. Explain the intended implementation plan.
3. Identify files to be created or changed.
4. Identify potential risks.
5. Wait for human review of the plan.

After implementation:

1. Report files changed.
2. Explain architectural decisions.
3. Report tests performed.
4. Report failures and limitations.
5. Provide evidence of verification.

The human project owner remains responsible for approving changes.

No agent may independently redefine the core Tribunal workflow.

---

**End of Project Specification**