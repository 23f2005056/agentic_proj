# First Real Run Through the Local Application

**Project ID:** TRB-JS-001
**Run ID:** `1e76bf47-38f5-438f-9a3b-c5237e430c96`
**Run date:** 26 December 2026, 09:04:43 to 09:10:21 UTC
**Technical execution:** all seven agents completed, one attempt each, one at a time.
**Content quality:** not reviewed. The arguments and verdicts of this run have not been checked against the series.

This is the first real seven-agent run made by the application itself. Earlier live calls were made by the Stage A and Stage B verification scripts. A technical pass means that the pipeline worked. It does not mean that the arguments or verdicts are accurate.

## 1. Source of the figures

Everything below was read from the saved records of this run (`case_runs`, `agent_executions` and `audit_events`) in the local PostgreSQL 17.12 database, in read-only sessions. No provider call was made for this report. The user started the run and reported its completion.

## 2. Execution summary

| Item | Value |
|---|---|
| Run status | `COMPLETED` |
| Status changes | `CREATED` → `ADVOCATES_RUNNING` → `JUDGES_RUNNING` → `COMPLETED` |
| Agents | 4 advocates and 3 judges, all `COMPLETED` |
| Attempts | 7: one per agent, no retry and no error |
| Requested and served model (all calls) | `qwen/qwen4-35b-a3b` |
| Provider | OpenRouter; upstream provider Venice for all calls |
| Prompt versions | Advocates 1.0.0, judges 1.0.0 |
| Run duration | 338.17 s (5 min 38 s) |
| Tokens | 25,805 input, 67,960 output, 93,765 total |
| Cost | Not available: the application does not record it |

## 3. Agents, in execution order

| Order | Agent | Status | Attempt | Started (UTC) | Completed (UTC) | Duration | Input tokens | Output tokens | Total tokens |
|---|---|---|---|---|---|---|---|---|---|
| 1 | ADV-01 Jon Snow | COMPLETED | 1 | 09:04:43.334 | 09:06:10.919 | 87.59 s | 889 | 15,044 | 15,933 |
| 2 | ADV-02 Tyrion Lannister | COMPLETED | 1 | 09:06:10.971 | 09:07:12.970 | 62.00 s | 879 | 12,698 | 13,577 |
| 3 | ADV-03 Daenerys Targaryen | COMPLETED | 1 | 09:07:13.023 | 09:07:40.841 | 27.82 s | 887 | 5,351 | 6,238 |
| 4 | ADV-04 Grey Worm | COMPLETED | 1 | 09:07:40.884 | 09:08:20.687 | 39.80 s | 883 | 8,346 | 9,229 |
| 5 | JUD-01 Judge A | COMPLETED | 1 | 09:08:20.777 | 09:08:52.755 | 31.98 s | 7,437 | 6,804 | 14,241 |
| 6 | JUD-02 Judge B | COMPLETED | 1 | 09:08:52.801 | 09:09:32.108 | 39.31 s | 7,413 | 8,412 | 15,825 |
| 7 | JUD-03 Judge C | COMPLETED | 1 | 09:09:32.152 | 09:10:21.169 | 49.02 s | 7,417 | 11,305 | 18,722 |
| | **Total** | | **7** | | | **337.51 s** | **25,805** | **67,960** | **93,765** |

Each duration is the time from `started_at` to `completed_at`. It includes validation, so it is not the provider's latency alone.

**Sequential execution:** each agent started after the previous one had completed, 0.04 to 0.09 seconds later. No two attempts overlapped.

## 4. Verdicts

| Judge | Verdict |
|---|---|
| JUD-01 Judge A: Duty and Right (Kant-inspired) | NOT JUSTIFIED |
| JUD-02 Judge B: Harm and Liberty (Mill-inspired) | NOT JUSTIFIED |
| JUD-03 Judge C: Power and Responsibility (Arendt-inspired) | NOT JUSTIFIED |

These are three separate, independent outputs. They are not a combined verdict and not a final human judgment. The final judgment stays with the human.

## 5. Checks on the saved records

These were made offline, with the application's own validation and hash functions:

- All seven stored outputs pass validation, and each equals the parsed raw output.
- All seven stored input hashes and output hashes match the stored text.
- The three judges received an identical user message, each with its own system message.
- The judges' input was built from the four completed advocate attempts of this run.
- The audit trail has 25 events: 1 `RUN_CREATED`, 3 `RUN_STATUS_CHANGED`, 7 `EXECUTION_STARTED`, 7 `VALIDATION_PASSED` and 7 `EXECUTION_COMPLETED`. It has no failure, retry or reconciliation event.

## 6. What this run does not show

- **Accuracy.** The prompts are the same version (1.0.0) as in Stage B, whose content was not accepted as validated (`STAGE_B_LIVE_HUMAN_REVIEW.md`). Passing validation says nothing about factual quality.
- **Cost.** No cost is stored, so none is given here.
- **Real failures and retries.** None occurred. They have been tested only with a mocked provider.
- **Concurrent live calls, hosted databases and deployment.** None was part of this run.

The records exist only in the local database. They are lost if its Docker volume (`tribunal-local-data`) is deleted.
