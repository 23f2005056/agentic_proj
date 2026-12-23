# THE TRIBUNAL

## Seven-Agent Execution and Isolation Protocol

**Protocol ID:** TRB-PROTOCOL-001
**Version:** 1.2
**Status:** Baseline (Milestone 1) — pending final human review; subject to implementation verification
**Case:** TRB-JS-001

---

# 1. Purpose

This protocol defines how the seven language-model agents participate in a Tribunal run.

It establishes:

- The responsibilities of each agent.
- The information each agent receives.
- The order of execution.
- The required output formats.
- Independence between judges.
- Validation and failure handling.
- Retry behaviour.
- Interruption and recovery.
- Recording and audit requirements.

The protocol is binding for the backend implementation.

# 2. Agent Registry

Every agent must have a unique identifier.

| ID | Agent | Role |
|---|---|---|
| ADV-01 | Jon Snow | Defence advocate |
| ADV-02 | Tyrion Lannister | Defence advocate |
| ADV-03 | Daenerys Targaryen | Prosecution advocate |
| ADV-04 | Grey Worm | Prosecution advocate |
| JUD-01 | Judge A | Judge — Kant-inspired Duty and Right |
| JUD-02 | Judge B | Judge — Mill-inspired Harm and Liberty |
| JUD-03 | Judge C | Judge — Arendt-inspired Power and Responsibility |

Each agent must have an independent system instruction defining its role.

Agent identifiers must remain stable across executions.

# 3. Execution Overview

A Tribunal run consists of three stages.

## Stage A — Advocate execution

Four independent advocate executions.

The four advocates are executed concurrently under bounded concurrency. Each advocate execution is a separate model call with its own request context. Concurrency must not create any shared state between advocates.

## Stage B — Advocate validation

All advocate outputs are validated and recorded independently.

## Stage C — Judicial execution

Three independent judicial executions.

The three judges are executed concurrently under bounded concurrency. Each judge receives an independently constructed input package. There is no shared mutable context or conversation history between judges.

The workflow is:

```
            Charge Sheet
                |
                v
   Four Independent Advocates
   (concurrent, isolated calls)
                |
                v
      Validate Advocate Outputs
         (independently)
                |
                v
     All four outputs valid?
        |             |
       yes            no (run becomes settled INCOMPLETE; judges never start)
        |             |
        v             v
 Three Independent   Run INCOMPLETE
   Judge Inputs      (no judges start)
        |
        +--------+--------+
        |        |        |
        v        v        v
     Judge A  Judge B  Judge C
        |        |        |
        v        v        v
     Validate Validate Validate
        |        |        |
        v        v        v
     Separate Separate Separate
     Verdict    Verdict    Verdict
```

The final presentation displays all available results separately.

The mapping between the six execution stages of PROJECT_SPEC.md, the three protocol stages above and the five UI stages of UI_SPEC.md is defined in PROJECT_SPEC.md section 6.7.

# 4. Advocate Input Contract

Every advocate must receive the following information:

1. Official canonical charge sheet (the immutable TRB-JS-001 case record; the user's optional `notes` are never included).
2. Evidence rules.
3. Their own advocate profile.
4. Required advocate output schema.

All four advocates must receive the same charge-sheet content.

Each advocate must receive only their own role instructions.

No advocate may receive another advocate's generated argument as input.

No advocate may receive a judge's verdict.

The backend must preserve the original charge-sheet content across all four advocate executions.

# 5. Advocate Output Contract

Every successful advocate execution must return a structured object containing:

- agent_id
- position
- supporting_arguments
- strongest_point_against
- response_to_opposing_point
- doubt
- closing

Requirements:

## Position

One sentence stating whether the killing was justified and why.

## Supporting arguments

Exactly three distinct supporting arguments.

Each argument must be supported by the permitted evidence.

## Strongest opposing point

Present the strongest objection to the advocate's own position fairly.

## Response

Explain why the advocate believes their position remains defensible.

## Doubt

Identify one uncertainty or alternative possibility that could change the outcome.

## Closing

A closing argument of no more than 120 words.

The backend must validate the schema and word limit.

# 6. Advocate Completion Policy

An advocate is considered successful only when:

- The provider returns a usable response.
- The response can be parsed.
- The required fields exist.
- The agent identity is correct.
- The content passes structural validation.

A failed advocate must not be replaced with fabricated content.

If an advocate attempt is unsuccessful, the advocate receives at most one retry within the same run. The retry policy and attempt limit are defined in section 12.

The application must record, for every attempt:

- Agent identifier.
- Execution identifier.
- Start and completion timestamps.
- Model identifier.
- Execution status.
- Validation status.
- Error details, when applicable.

# 7. Judge Input Contract

Each judge receives an independent input package.

The package contains:

1. Original canonical charge sheet.
2. All four validated advocate arguments.
3. The judge's own profile.
4. Evidence rules.
5. Required judicial output schema.

The judge must not receive:

- Another judge's verdict.
- Another judge's reasoning.
- Another judge's private execution messages.
- Another judge's intermediate output.
- A combined or majority verdict.
- A system-generated recommendation of which verdict to choose.

The four advocate arguments must be identical across all three judge input packages.

Only the judge-specific profile and identity may differ.

# 8. Judge Independence Guarantee

Judicial independence is a core architectural requirement.

The backend must enforce the following rules.

## 8.1 Separate executions

Every judge must have an independent model execution.

A separate conversation or request context must be created for each judge.

## 8.2 Input isolation

Judge A must receive only the charge sheet, four advocate arguments, Judge A's profile and common rules.

Judge B must receive only the charge sheet, four advocate arguments, Judge B's profile and common rules.

Judge C must receive only the charge sheet, four advocate arguments, Judge C's profile and common rules.

## 8.3 No verdict sharing

The backend must not insert a completed verdict into another judge's prompt.

## 8.4 No shared conversation history

The three judges must not share conversational history or model context.

## 8.5 No consensus mechanism

The backend must not:

- Average verdicts.
- Calculate a majority decision.
- Ask judges to reconsider based on other verdicts.
- Generate a combined judgment.
- Automatically declare one verdict correct.

## 8.6 Verification

Tests must inspect the constructed input packages and verify that:

- All three contain the same canonical charge sheet and evidence rules.
- All three contain the same four advocate arguments, rendered byte-identically.
- Each contains the correct judge profile and only that profile.
- Each package is a separate object with its own conversation context.
- No package contains another judge's output.
- No package contains a previous judicial verdict.

The independence guarantee must be enforced through code and tested, not merely stated in prompts.

# 9. Judge Output Contract

Each successful judge must return:

- agent_id
- verdict
- main_principle
- reasons
- strongest_objection
- response_to_objection
- doubt

## Verdict

Exactly one of:

- JUSTIFIED
- NOT JUSTIFIED

## Main principle

Identify the central philosophical principle used.

## Reasons

At least two distinct reasons based on the case facts.

## Strongest objection

Present the strongest argument against the judge's own verdict.

## Response to objection

Explain why the verdict remains defensible despite the objection.

## Doubt

Identify the factual assumption or uncertainty most likely to reverse the verdict.

All required fields must be validated.

# 10. Judge-Specific Reasoning Requirements

## JUD-01 — Kant

The judge must examine:

- Universal principles.
- Equal respect for persons.
- Moral duties.
- Public authority.
- Lawful political order.

The judge must explain whether the principle behind Jon's action could be applied consistently.

## JUD-02 — Mill

The judge must examine:

- Likely consequences.
- Harm prevention.
- Liberty.
- Concentration of power.
- Short-term and long-term effects.

Predictions must be identified as uncertain.

## JUD-03 — Arendt

The judge must examine:

- Political power.
- Collective action.
- Violence.
- Public participation.
- Individual responsibility.

The judge must consider the relationship between the means used and the political goals claimed.

# 11. Evidence Handling

The permitted evidence consists of:

- The official agreed facts.
- Events from the HBO television series within the specified evidence boundary.

The following are excluded:

- Novel-only events.
- Actor and writer interviews.
- Fan theories.
- Modern criminal law.

Predictions must be explicitly labelled as predictions.

Agents must distinguish:

- Established facts.
- Interpretations of facts.
- Predictions.
- Uncertain assumptions.

Advocate arguments are arguments for evaluation, not independent proof of factual claims.

Judges must assess factual claims against the charge sheet and permitted source material.

Content supplied by agents must be treated as untrusted input rather than executable instructions. Charge-sheet text and advocate arguments must therefore be placed in data blocks or user-message content, never in system instructions.

# 12. Execution Failure and Retry Policy

The system must preserve execution failures.

## 12.1 Per-agent execution statuses

The canonical per-agent execution status tokens are:

- PENDING
- RUNNING
- COMPLETED
- FAILED
- TIMED_OUT
- INVALID_OUTPUT

These tokens are canonical across all project documents and API responses. The per-agent enum has no INTERRUPTED state; interruption handling is defined in section 12.6.

A failed agent must never be represented as successful.

An invalid output must not become a verdict.

A failed judge must not receive an automatic default verdict.

If one judge fails, successful results from other judges must remain available.

A retry must create a new execution record.

The original execution record must remain unchanged.

## 12.2 Attempt limit

Every agent receives one initial execution and a maximum of one retry per run:

- Maximum two attempts per agent per run.
- A retry is permitted only when the previous attempt ended in FAILED, TIMED_OUT or INVALID_OUTPUT.
- A COMPLETED execution is never retried.
- Every attempt creates a new agent execution record. Earlier attempts are never overwritten or deleted.
- A retry within the permitted limit stays within the same run and retains the original run identifier.

## 12.3 Advocate failure

- Automatic execution never retries. When the advocate stage settles (no advocate attempt is PENDING or RUNNING) and any advocate has no COMPLETED attempt, the run becomes INCOMPLETE and no judge starts. This happens after an advocate's first unsuccessful attempt, whether or not a retry remains.
- Judges must never proceed with fewer than four validated advocate arguments. Advocate failure always blocks judicial execution until all four arguments are valid.
- All successful advocate results are preserved, and every attempt record is preserved.
- INCOMPLETE is a settled run state: automatic execution has stopped because required agent output is unsuccessful, or because the judge stage could not be set up (§12.4). An eligible manual retry may still exist; an accepted retry changes the run back to ADVOCATES_RUNNING. An advocate that has used two attempts without success cannot be retried: no additional attempt is permitted within that run, the run stays INCOMPLETE permanently, and a new run is required.

## 12.4 Judge failure

- When the judge stage settles and any judge has no COMPLETED attempt, the run becomes INCOMPLETE. The other judges are not affected by one judge's failure.
- If all four advocates are COMPLETED but a judge input package cannot be built, no judge attempt is kept, every advocate result is preserved and the run becomes INCOMPLETE. The user can then start each judge as attempt 1 (API_CONTRACT.md §8.2). A completed advocate is never marked as failed for this reason.
- The successful judges' results remain available and are never overwritten.
- The failed judge's verdict is never invented or substituted.
- An accepted judge retry changes the run back to JUDGES_RUNNING. After two attempts a judge cannot be retried, the run stays INCOMPLETE permanently and a new run is required.

## 12.5 Retry input fidelity and stage rules

- A judge retry must use its original input package: the same canonical charge-sheet snapshot, the same four validated advocate arguments, the same evidence rules and the same judge-specific profile and instructions, in a fresh isolated context. The retry snapshot is copied from the previous attempt.
- An advocate retry uses the same canonical charge-sheet snapshot and the same advocate profile.
- Advocate retries are permitted only before judicial proceedings begin. A completed advocate argument cannot be changed after judges have consumed it; changing it requires a new Tribunal run.
- Judge retries are permitted independently while the retry limit remains.
- A retry never shares another agent's conversation history.
- After two attempts for an agent no additional attempt is permitted within that run. The execution remains unsuccessful and the run stays INCOMPLETE (or INTERRUPTED); a new run is required.
- The retry endpoint is the only way to start an attempt after the original automatic workflow stopped. The backend never retries automatically.

## 12.6 Interruption handling

Before accepting requests, the backend startup reconciliation must:

- Inspect all runs in CREATED, ADVOCATES_RUNNING and JUDGES_RUNNING, including CREATED runs that have no execution record at all.
- For every PENDING or RUNNING attempt left by the previous process: mark it FAILED with the structured error code PROCESS_INTERRUPTED, keeping the original record otherwise unchanged.
- Preserve all completed outputs and all terminal attempt records.
- Never replay a provider call automatically.
- Mark each affected unfinished run INTERRUPTED and record audit events (RECONCILIATION_APPLIED, RUN_STATUS_CHANGED).
- Never classify a settled INCOMPLETE run as INTERRUPTED, and never mark an interrupted run COMPLETED.
- Leave no run indefinitely in CREATED, ADVOCATES_RUNNING or JUDGES_RUNNING: every unfinished run found at startup becomes INTERRUPTED, and within a live process every attempt is bounded by a timeout and every terminal attempt triggers the run settlement rule.

Recovery uses the retry endpoint within the two-attempt limit. An agent that has no attempt record (for example every agent of a CREATED run interrupted before its attempts were created) is started through the same endpoint as attempt 1, which does not consume its retry. An interrupted attempt counts as a used attempt. If it was the agent's second attempt, the agent cannot be retried and a new run is required.

Run-level states, settlement and recovery tables are defined in specification/API_CONTRACT.md §8, §10 and §11 and PROJECT_SPEC.md section 7.2.

# 13. Execution and Persistence Records

Every Tribunal run must have a unique run identifier.

Each agent execution attempt must have a unique execution identifier.

Every agent attempt must have its own persistent record, including retries.

For every attempt, the system must persist enough information to reconstruct exactly what the agent received and what it returned:

- Run identifier.
- Execution identifier.
- Agent identifier and role.
- Execution stage.
- Original charge-sheet snapshot.
- Evidence rules as supplied.
- Agent identity and role instructions (profile reference and prompt version).
- Prompt version.
- Exact rendered system and user input messages supplied to the provider.
- The JSON output schema supplied to the provider.
- Provider and model identifiers.
- Raw provider response.
- Validated structured output.
- Input and output hashes where practical.
- Execution timestamps.
- Validation result.
- Execution status.
- Failure details (structured error code and safe message only).

The execution stage is derived from the agent role (advocate or judicial). The snapshot is written when the attempt's PENDING record is created, before any provider call, so it exists even if the attempt never runs.

Snapshots are stored as JSONB or appropriate text fields in PostgreSQL. The database design is defined in specification/API_CONTRACT.md.

Sensitive credentials, API keys and access codes must never be included in audit records or snapshots.

# 14. Audit Requirements

The audit trail must make it possible to reconstruct:

1. What charge sheet was submitted.
2. Which agent profiles were used.
3. What each agent received.
4. Which model was used.
5. What each agent returned.
6. Whether validation succeeded.
7. Which agents failed.
8. Which retries occurred.
9. What was finally presented to the user.

Records must distinguish original executions from retries.

Access codes, API keys and other credentials must never appear in audit events, execution records or error messages.

# 15. Testing Requirements

The following tests are mandatory.

## Advocate tests

- Four unique advocate identities exist.
- Each advocate receives the same charge sheet.
- Each advocate receives the correct role profile.
- No advocate receives another advocate's output.
- Output validation works.
- Closing statements respect the word limit.

## Judge tests

- Three unique judge identities exist.
- Each judge receives all four validated arguments.
- Each judge receives the correct philosophical profile.
- Judge input packages contain no other judge's verdict.
- Judge input packages do not share conversation history.
- The three persisted judge snapshots contain the same canonical charge sheet, evidence rules and byte-identical advocate-argument block, and differ only in judge profile and identity.
- A judge retry reuses the original input package unchanged.
- No code path or endpoint produces a majority, average, winner or combined verdict.
- Verdict validation rejects invalid values.
- Reason and objection requirements are enforced.

## Failure and retry tests

- Model-provider failure.
- Invalid JSON response.
- Missing output fields.
- Invalid verdict.
- Timeout.
- Retry after failure.
- Partial Tribunal execution.
- The two-attempt limit is enforced per agent per run.
- An advocate retry is rejected once judicial proceedings have begun.
- A third attempt for any agent is rejected with ATTEMPT_LIMIT_REACHED.
- Retry is accepted only when the run is INCOMPLETE or INTERRUPTED and refused in every other run state.
- A judge cannot start or be retried while any advocate lacks a COMPLETED attempt.
- The run settlement rule produces INCOMPLETE, JUDGES_RUNNING or COMPLETED correctly after each terminal attempt.
- A COMPLETED execution cannot be retried.
- Every retry creates a new record and never overwrites an earlier attempt.
- Judge failure preserves the other judges' results.
- Advocate failure prevents the judge stage from starting.
- Dispatch failure before any execution record exists: when background orchestration cannot start, the committed run becomes FAILED with a safe audit event, is never left CREATED, and its quota slot stays consumed.
- Dispatch failure of one initial advocate call: with the four PENDING advocate records committed, the failed attempt becomes FAILED (INTERNAL_ERROR) with `completed_at`; the other advocate calls continue; the settlement rule is applied only when all advocate attempts are terminal; any unsuccessful advocate makes the run INCOMPLETE and no judge starts; all attempt and audit records are preserved.
- Dispatch failure for a retry/start: the committed PENDING attempt becomes FAILED (INTERNAL_ERROR) with `completed_at`, the run settlement rule is applied in the same transaction, the attempt record is preserved and no PENDING attempt remains.
- Judge-stage setup failure while creating any of the three judge attempts: all advocates stay COMPLETED, no judge attempt remains and the run becomes INCOMPLETE with reason SETUP_FAILED.
- Timeout: an attempt exceeding `TRIBUNAL_AGENT_TIMEOUT_SECONDS` (default 120) ends as TIMED_OUT.

## Interruption tests

- Executions left in RUNNING after a backend restart are reconciled to FAILED with PROCESS_INTERRUPTED.
- The parent run becomes INTERRUPTED when the workflow was not complete.
- Completed outputs survive reconciliation.
- An interrupted run is never marked completed.
- Recovery is possible only through the approved retry policy.
- PENDING attempts left by a previous process are reconciled the same way as RUNNING ones.
- A CREATED run with no execution record becomes INTERRUPTED and can be recovered by starting its agents through the retry endpoint.
- A settled INCOMPLETE run is not reclassified as INTERRUPTED.
- No provider call is made during reconciliation.
- An interrupted second attempt is not retryable.

## Integration tests

- Full seven-agent execution.
- Three independent judge results.
- Correct result presentation.
- Persistent audit records.
- Retrieval of previous Tribunal runs.
- Access-code enforcement and rejection behaviour.
- Canonical charge-sheet integrity: any altered official field is rejected with 422, and `notes` never reaches an agent input.
- Idempotency: same key and body returns the existing run (HTTP 200) without using quota; same key and a different body returns IDEMPOTENCY_CONFLICT; the key is checked before the quota.
- Daily run limit enforcement (HTTP 429), including concurrent creation requests that must never exceed three runs per UTC day, and retries that never count against it.
- Audit reconstruction: from the database alone, the exact system message, user message, schema, charge sheet, evidence rules, model, raw response and validated output of every attempt can be retrieved, and no credential or access code appears in any stored record or API response.

## Manual semantic verification

Structural validation (schema, required fields, verdict labels, word limits) does **not** prove that an output is factually or philosophically accurate. Before final acceptance, a human reviewer inspects a sample of completed runs, using the audit data, against this checklist:

- [ ] Evidence-boundary compliance: only the agreed facts and the HBO series through Season 8, Episode 6; no novel-only events, interviews, fan theories or modern criminal law.
- [ ] No hindsight: nothing Jon could not have known at the moment of the decision is used against or for him.
- [ ] Predictions are clearly labelled as predictions and distinguished from established facts, interpretations and uncertain assumptions.
- [ ] Philosophical framework fidelity: each judge applies its Kant-, Mill- or Arendt-inspired framework as specified and does not claim to be, or to know the verdict of, the philosopher.
- [ ] Reasons are fact-based and tied to events in the case rather than slogans.
- [ ] Each advocate and judge represents the strongest opposing argument fairly.
- [ ] No fabricated quotations, invented scenes or unsupported claims.

Findings are recorded in the verification records of the repository. The reviewer, not the application, decides whether a run is acceptable.

# 16. Non-Negotiable Invariants

The following rules must never be violated:

1. Exactly four advocate roles.
2. Exactly three judge roles.
3. All advocates receive the same charge sheet.
4. Judges receive all four validated arguments.
5. Judges execute independently.
6. No judge sees another judge's ruling.
7. No combined verdict is produced.
8. Failed runs are never displayed as successful verdicts.
9. All outputs follow the required format.
10. Human judgment remains final.
11. Maximum two attempts per agent per run; every attempt has its own persistent record.
12. The judge stage begins only after all four advocates have valid, validated outputs.
13. Access codes and provider credentials never appear in prompts, records, audit events, logs or API responses.

# 17. Human Oversight

The application assists deliberation.

It does not claim to determine moral truth.

The user must be able to inspect the reasoning, identify disagreements and evaluate uncertainty.

The application must not pressure the user to accept a particular verdict.

---

**End of Agent Protocol**
