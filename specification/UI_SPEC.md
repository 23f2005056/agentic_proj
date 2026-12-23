# THE TRIBUNAL — USER INTERFACE SPECIFICATION

**Project ID:** TRB-JS-001
**Document:** UI Specification
**Version:** 1.1
**Status:** Baseline (Milestone 1) — pending final human review; subject to implementation verification

---

## 1. Purpose

The Tribunal interface allows a user to submit an agreed historical case to four advocate agents and three independent judge agents.

The interface must make the process understandable, transparent and auditable. Users must be able to distinguish between completed executions, failed executions, pending executions and actual verdicts.

The interface must not decide the case on behalf of the user. The three judicial verdicts must remain separate.

## 2. Design Principles

1. **Clarity:** The user should understand what each stage does.
2. **Transparency:** Actual agent outputs and execution statuses must be visible.
3. **Independence:** Judge agents must not see one another's verdicts.
4. **Traceability:** Every execution must have an identifiable record.
5. **Human oversight:** The application presents arguments and verdicts but does not make the final human decision.
6. **Honest failure handling:** Failed or invalid executions must never be displayed as verdicts.
7. **Consistency:** All agents must receive the appropriate agreed case material and instructions.

## 3. Application Navigation

The application should have the following primary sections:

- **Home:** Project introduction and case overview.
- **Tribunal:** Main case execution interface.
- **Arguments:** Advocate arguments and supporting reasoning.
- **Judgments:** Three independent judicial verdicts.
- **Audit Trail:** Execution records, timestamps, statuses and relevant inputs.
- **About:** Explanation of the project, its agents and limitations.

Navigation should remain simple and consistent across pages.

## 4. Home Page

The home page should contain:

- Application name: The Tribunal.
- A short description of the agentic decision-making process.
- Case identifier: TRB-JS-001.
- Case title: The Judgment of Jon Snow.
- A concise description of the central question.
- A button labelled **Enter the Tribunal**.

The page should explain that AI agents provide arguments and independent judgments, while the final decision remains with the human user.

## 5. Case Overview and Charge Sheet

Before execution, the user should see the agreed case information.

Display:

- Defendant: Jon Snow (Aegon Targaryen).
- Deceased: Daenerys Targaryen.
- Decision under review, central question and evidence boundary exactly as returned by `GET /api/cases/TRB-JS-001` (the canonical record). The question is whether Jon Snow was justified in killing Daenerys, based on what he knew at that moment and what he could sensibly expect to happen next; the evidence boundary is the HBO television series through Season 8, Episode 6.
- Allowed verdicts: JUSTIFIED and NOT JUSTIFIED.

The interface must clearly communicate that real-world criminal law, novels, interviews and fan theories are outside the agreed evidence scope.

The charge sheet should be visible before the user starts the proceedings. The official fields are displayed read-only; only the optional notes field is editable.

Next to the notes field the interface must show a clear, always-visible warning, for example: "Do not enter sensitive personal or private information. Notes are not given to the agents, but they are stored permanently as part of the audit record and can be read by anyone who has the shared access code." The notes field must not be presented as a way to influence the agents.

## 6. Main Tribunal Workflow

The primary workflow consists of the following stages:

### Stage 1 — Case Review

The user reviews the case details, charge sheet and evidence boundaries.

### Stage 2 — Advocate Proceedings

The four advocates are executed independently and concurrently:

1. Jon Snow — Defence.
2. Tyrion Lannister — Defence.
3. Daenerys Targaryen — Prosecution.
4. Grey Worm — Prosecution.

Each advocate receives the agreed charge sheet and their own role instructions.

The interface should display four separate advocate panels.

Each panel should show:

- Agent name and role.
- Execution status.
- Position.
- Three supporting points.
- Strongest opposing point and response.
- Doubt.
- Closing statement.

The user should be able to inspect each complete argument.

### Stage 3 — Advocate Validation

After advocate execution, the application validates the required output structure.

Display whether each advocate's output is valid.

Invalid outputs must be clearly identified and must not silently proceed as valid arguments.

If any advocate is unsuccessful when the advocate stage settles, the run becomes INCOMPLETE and the judicial stage does not start, even while a retry is still available. The interface must show this clearly and offer retry where the backend reports `retry_eligible`. After two attempts for an agent the run stays INCOMPLETE and a new run is required.

### Stage 4 — Judicial Proceedings

The three judges are executed independently and concurrently:

- JUD-01 Judge A — Duty and Right (Kant-inspired).
- JUD-02 Judge B — Harm and Liberty (Mill-inspired).
- JUD-03 Judge C — Power and Responsibility (Arendt-inspired).

Each judge receives:

- The same canonical charge sheet.
- The four validated advocate arguments.
- The evidence rules.
- Their own judicial profile and instructions.

A judge must not receive another judge's output, verdict or reasoning.

The interface should show three separate judge panels.

Each panel should display:

- Judge identity and philosophical framework.
- Execution status.
- Verdict.
- Main principle.
- At least two fact-based reasons.
- Strongest objection and response.
- Doubt that could change the verdict.

### Stage 5 — Judgment Presentation

Present the three judicial verdicts side by side.

The only permitted verdict labels are:

- JUSTIFIED
- NOT JUSTIFIED

Do not calculate a majority verdict, average the verdicts, combine their reasoning or produce an automatic final judgment.

The user must be able to compare the judges' reasoning and make their own final assessment.

## 7. Execution Status and Feedback

### 7.1 Per-agent execution states

Every agent execution must display one of the following states. These tokens are canonical and come directly from the backend:

| Status | Meaning |
|---|---|
| PENDING | Execution has not started. |
| RUNNING | Execution is currently in progress. |
| COMPLETED | Execution finished successfully. |
| FAILED | Execution failed. |
| TIMED_OUT | Execution exceeded the allowed time. |
| INVALID_OUTPUT | Execution returned an output that failed validation. |

Use clear visual distinctions between these states. Do not rely on colour alone; every state must also have a text label.

A failed execution must not be represented as an actual verdict.

If an agent fails, show:

- Agent name.
- Failure status.
- Available error information (safe error code and message only).
- Whether a retry is possible.

A retry must create a new identifiable execution record. The original failed execution must remain in the audit trail.

Retry and start controls are shown only for agents the backend reports as `retry_eligible` (derived from the API contract rules; the interface does not re-implement them). An agent that was never started because of an interruption or because the judge stage could not be set up is shown as PENDING with no attempt and offers a start control. Agents that have used two attempts show that no further attempt is permitted.

Do not display fabricated outputs or example verdicts as real execution results.

### 7.2 Run-level states

The overall Tribunal run has its own status, distinct from per-agent states:

| Run status | Meaning |
|---|---|
| CREATED | Run record created; execution not yet started. |
| ADVOCATES_RUNNING | Advocate executions are in progress. |
| JUDGES_RUNNING | Judge executions are in progress; all four advocate arguments are valid. |
| COMPLETED | All four advocates and all three judges completed successfully and passed validation. |
| INCOMPLETE | Settled run state: automatic execution has stopped because required agent output is unsuccessful, or because the judge stage could not be set up. An eligible manual retry may still exist; an accepted retry returns the run to a running state. After two attempts for an agent it remains INCOMPLETE and a new run is required. |
| FAILED | Unrecoverable setup failure before execution; no agent results exist. |
| INTERRUPTED | The backend restarted while the run was unfinished. Completed outputs are preserved; recovery is possible through retry or start of the missing agents within the two-attempt limit. |

An INCOMPLETE or INTERRUPTED run must be clearly distinguished from a COMPLETED run. An INCOMPLETE run may show successfully completed arguments and verdicts alongside the missing ones, and may offer retry where the retry policy permits it. COMPLETED means all four advocates and all three judges completed successfully and passed validation.

### 7.3 Polling

While a run is in a running state (CREATED, ADVOCATES_RUNNING, JUDGES_RUNNING), the interface polls the backend for run status and displays updates.

The polling behaviour must tolerate backend cold starts (for example on free hosting): network errors, timeouts or gateway errors during polling must be shown as a "connecting to the backend" state rather than as an execution failure, and polling must continue with back-off.

Polling stops when the run reaches a settled state: COMPLETED, INCOMPLETE, FAILED or INTERRUPTED. Polling resumes after the user triggers an accepted retry or start.

## 8. Interaction Model

The application should provide the following interactions:

- Review the case and charge sheet.
- Enter the shared access code when required (see 8.1).
- Start the proceedings.
- Inspect individual advocate arguments.
- Inspect individual judicial verdicts.
- View execution progress and status.
- Retry an eligible failed execution.
- Open the audit trail.
- Compare the three independent verdicts.

The start action should be clearly distinguishable from navigation actions.

Controls should be disabled when the corresponding operation is not available.

The interface must prevent accidental duplicate execution where possible and communicate when an execution is already running.

### 8.1 Access code

The deployed application is protected by a shared access code.

- The user enters the access code once through the application interface.
- The code is held in frontend memory only. It must not be persisted in localStorage, sessionStorage, cookies, URLs or any storage, and it must never be embedded in the frontend build.
- The code is sent to the backend over HTTPS in the `X-Tribunal-Access-Code` request header.
- If the backend rejects the code (HTTP 401), the interface must clearly indicate that access was denied and allow the user to re-enter the code. The reason shown must not reveal internal details.
- The access code must never be displayed in the audit trail or any results view, and the interface must never write it to storage or logs.

### 8.2 Daily run limit

The deployment allows a maximum of three new Tribunal runs per UTC calendar day.

- The limit is enforced by the backend, not only by the interface.
- When the limit is exceeded, the backend returns HTTP 429. The interface must show a clear message that the daily run limit has been reached and when the limit resets.
- Retries of existing runs do not count as new runs, so retry controls must remain available even when the daily limit is reached.

## 9. Information Hierarchy

The visual hierarchy should follow this order:

1. Case identity and central question.
2. Current workflow stage.
3. Agent execution status.
4. Advocate arguments.
5. Judicial verdicts.
6. Supporting reasoning.
7. Audit and technical details.

The most important information should be visible without requiring the user to search through technical logs.

Detailed execution information may be placed in expandable sections.

## 10. Audit Trail Interface

The audit trail should allow users to inspect the history of the proceedings.

Where available, each record should include:

- Case ID.
- Execution ID.
- Agent ID.
- Agent role.
- Execution stage.
- Attempt number.
- Start and completion timestamps.
- Execution status.
- Model/provider information.
- Input or input-reference information (the redacted input snapshot: canonical charge sheet, evidence rules, profile reference, prompt version, output schema and, for judges, references to the advocate executions; the rendered system and user messages are never returned by the API and must not be shown).
- Output or output-reference information.
- Validation result.
- Error details, if applicable (safe error code and message only).

The audit interface should distinguish between advocate executions, validation events and judge executions, and between original attempts and retries.

It should preserve the relationship between the case specification, context, agent instructions, execution records and verification results.

Rendered prompts, raw provider output, API keys, access codes and credentials must never be displayed.

## 11. Failure and Recovery Paths

The interface must account for the following situations:

**A. Advocate execution failure**

- Mark the affected advocate as FAILED (or TIMED_OUT / INVALID_OUTPUT where applicable).
- Preserve successful advocate outputs.
- Provide a retry option where the retry policy permits it.
- Do not silently substitute an invented argument.

**B. Invalid advocate output**

- Mark the execution as INVALID_OUTPUT.
- Show the validation issue.
- Do not pass invalid output to the judges as a validated argument.

**C. Judge execution failure**

- Mark only the affected judge as FAILED (or TIMED_OUT / INVALID_OUTPUT where applicable).
- Preserve the other judges' results.
- Do not replace the failed judge's verdict with a default verdict.

**D. Network or provider failure**

- Display an understandable error.
- Preserve available execution records.
- Allow an appropriate retry.

**E. Incomplete proceedings**

- Clearly identify which agents have not completed.
- Do not present incomplete proceedings as a complete Tribunal judgment.
- Show the run as INCOMPLETE (a settled run that cannot proceed automatically because required agent output is unsuccessful) and offer retry where the backend reports it as eligible. After two attempts for an agent, the run stays INCOMPLETE and requires a new run.
- If all four advocates completed but no judge has an attempt, explain that the judicial stage could not be started, keep showing the four arguments, and offer start for the judges the backend reports as eligible. Do not show any advocate as failed.

**F. Access denied**

- When the backend rejects the access code (HTTP 401), show a clear access-denied message.
- Allow the user to re-enter the code.
- Never display the entered code or internal validation details.

**G. Daily run limit reached**

- When a new run cannot be created because the daily limit is reached (HTTP 429), show a clear message explaining the limit and the reset time.
- Keep retry controls for existing runs available, because retries do not count against the limit.

**H0. Dispatch failure**

- If the run is reported FAILED (by an HTTP 500 that carries the run, or by the run status while polling after a 202), show the run as FAILED with a safe message and explain that a new run is needed and that the attempt used one daily run.
- If a retry or start could not be dispatched, show the new attempt as FAILED (INTERNAL_ERROR) and the run's settled state; offer another retry only if the backend still reports `retry_eligible`.

**H. Interrupted run**

- When a run shows INTERRUPTED (backend restart with unfinished executions), explain that the proceedings were interrupted and which agents did not complete.
- Preserve and continue to display all completed outputs.
- Offer retry for interrupted agents and start for agents that never started, where the backend reports them as eligible.
- If an interrupted agent had already used its second attempt, state that no further attempt is permitted and that a new run is required.
- Never present an interrupted run as completed.

## 12. Responsive Design and Accessibility

The application should work on desktop and mobile browsers.

Requirements:

- Readable typography.
- Consistent spacing and alignment.
- Clear labels for buttons and status indicators.
- Sufficient contrast.
- Keyboard-accessible interactions.
- Responsive layouts for advocate and judge panels.
- Avoid relying on colour alone to communicate execution status.

Desktop should prioritize side-by-side comparison where appropriate. On smaller screens, panels may be stacked vertically.

## 13. Visual Direction

The interface should have a formal, professional courtroom-inspired visual identity.

Suggested direction:

- Dark navy, charcoal or similarly restrained backgrounds.
- Neutral surfaces for information panels.
- Subtle gold or muted accent colours.
- Clear typography.
- Consistent cards for advocates and judges.
- Minimal decorative elements.

The design must prioritize readability and information clarity over visual effects.

## 14. UI Verification Criteria

The interface is considered acceptable when:

1. The case details and evidence boundaries are visible.
2. All four advocates have separate identifiable panels.
3. All three judges have separate identifiable panels.
4. Agent statuses accurately reflect backend execution states.
5. Advocate outputs can be inspected individually.
6. Each judge's verdict and reasoning can be inspected individually.
7. Judges' verdicts are displayed separately without automatic aggregation.
8. Failed executions are clearly distinguished from successful verdicts.
9. The user can inspect the audit trail.
10. The application works on desktop and mobile browsers.
11. No fabricated agent output is presented as a real result.
12. The interface makes the user's final decision-making responsibility clear.
13. The access code is requested through the interface, held in memory only and never displayed in records.
14. Run-level statuses (including INCOMPLETE and INTERRUPTED) are displayed distinctly from per-agent statuses.
15. The daily run limit and its 429 response are communicated clearly, and retries remain available when the limit is reached.
16. The notes field carries the privacy warning of section 5.
17. A failed dispatch is shown as a failed run or failed attempt with a safe message, never as a perpetual loading state.

---

**End of UI Specification**
