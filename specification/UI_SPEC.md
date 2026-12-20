# THE TRIBUNAL — USER INTERFACE SPECIFICATION

**Project ID:** TRB-JS-001  
**Document:** UI Specification  
**Version:** 1.1  
**Status:** Approved baseline — Milestone 1 reconciliation, subject to implementation verification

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
- Central question: Whether Jon Snow was justified in killing Daenerys based on what he knew at the time and what he could reasonably expect to happen next.
- Evidence boundary: HBO's Game of Thrones through Season 8, Episode 6.
- Allowed verdicts: JUSTIFIED and NOT JUSTIFIED.

The interface must clearly communicate that real-world criminal law, novels, interviews and fan theories are outside the agreed evidence scope.

The charge sheet should be visible before the user starts the proceedings.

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

If any advocate remains unsuccessful after its permitted attempts, the run becomes INCOMPLETE and the judicial stage does not start. The interface must show this clearly and offer retry where the retry policy permits it.

### Stage 4 — Judicial Proceedings

The three judges are executed independently and concurrently:

- Judge A — Duty and Right (Kant-inspired).
- Judge B — Harm and Liberty (Mill-inspired).
- Judge C — Power and Responsibility (Arendt-inspired).

Each judge receives:

- The same agreed charge sheet.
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

Do not display fabricated outputs or example verdicts as real execution results.

### 7.2 Run-level states

The overall Tribunal run has its own status, distinct from per-agent states:

| Run status | Meaning |
|---|---|
| CREATED | Run record created; execution not yet started. |
| ADVOCATES_RUNNING | Advocate executions are in progress. |
| JUDGES_RUNNING | Judge executions are in progress; all four advocate arguments are valid. |
| COMPLETED | All seven agents completed successfully and passed validation. |
| INCOMPLETE | One or more agents are unsuccessful after the permitted attempts; some results may still be available. |
| FAILED | Unrecoverable setup failure before execution; no agent results exist. |
| INTERRUPTED | The backend process restarted with unfinished executions; recovery is possible through retry. |

An INCOMPLETE or INTERRUPTED run must be clearly distinguished from a COMPLETED run. An INCOMPLETE run may show successfully completed arguments and verdicts alongside the missing ones, and may offer retry where the retry policy permits it.

### 7.3 Polling

While a run is in a non-terminal state (CREATED, ADVOCATES_RUNNING, JUDGES_RUNNING), the interface polls the backend for run status and displays updates.

The polling behaviour must tolerate backend cold starts (for example on free hosting): network errors, timeouts or gateway errors during polling must be shown as a "connecting to the backend" state rather than as an execution failure, and polling must continue with back-off.

Polling stops when the run reaches COMPLETED, INCOMPLETE, FAILED or INTERRUPTED.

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
- The access code must never be displayed in the audit trail or any results view.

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
- Input or input-reference information.
- Output or output-reference information.
- Validation result.
- Error details, if applicable (safe error code and message only).

The audit interface should distinguish between advocate executions, validation events and judge executions, and between original attempts and retries.

It should preserve the relationship between the case specification, context, agent instructions, execution records and verification results.

Sensitive API keys, access codes and credentials must never be displayed.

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
- Show the run as INCOMPLETE and offer retry where the retry policy permits it.

**F. Access denied**

- When the backend rejects the access code (HTTP 401), show a clear access-denied message.
- Allow the user to re-enter the code.
- Never display the entered code or internal validation details.

**G. Daily run limit reached**

- When a new run cannot be created because the daily limit is reached (HTTP 429), show a clear message explaining the limit and the reset time.
- Keep retry controls for existing runs available, because retries do not count against the limit.

**H. Interrupted run**

- When a run shows INTERRUPTED (backend restart with unfinished executions), explain that the proceedings were interrupted and which agents did not complete.
- Preserve and continue to display all completed outputs.
- Offer retry where the retry policy permits it.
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

---

**End of UI Specification**
