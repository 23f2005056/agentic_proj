# First Live Version 2 Run

**Project ID:** TRB-JS-001
**Run ID:** `b3c072d7-5707-4a51-bdaf-11cd36c54cec`
**Started:** 28 December 2026, 09:46:18 UTC
**Completed:** 28 December 2026, 10:07:33 UTC, after one manual retry
**Technical execution:** `COMPLETED`. Seven agents, seven different models, eight attempts.
**Content quality:** not reviewed. No human has checked the arguments or verdicts of this run.

In Version 2 each agent is played by a different LLM (see [TWO_VERSIONS.md](../TWO_VERSIONS.md)). A completed run means that the pipeline worked. It does not mean that the arguments or verdicts are accurate.

The figures come from the application's audit endpoint, `GET /api/runs/{run_id}/audit`.

## 1. Attempts

All calls went through OpenRouter, one at a time. The model that answered was the requested one in every completed attempt. Prompt versions: advocates 1.0.0, judges 1.0.0.

| Agent | Attempt | Model | Status | Started (UTC) | Duration | Input tokens | Output tokens | Total tokens |
|---|---|---|---|---|---|---|---|---|
| ADV-01 Jon Snow | 1 | `qwen/qwen4-35b-a3b` | COMPLETED | 09:46:18 | 50.51 s | 889 | 6,826 | 7,715 |
| ADV-02 Tyrion Lannister | 1 | `mistralai/mistral-5-flash` | COMPLETED | 09:47:08 | 49.01 s | 980 | 7,412 | 8,392 |
| ADV-03 Daenerys Targaryen | 1 | `deepseek/deepseek-v4.1-flash-1214` | COMPLETED | 09:47:58 | 6.61 s | 1,040 | 814 | 1,854 |
| ADV-04 Grey Worm | 1 | `meta/muse-ember-1.1` | COMPLETED | 09:48:04 | 26.82 s | 949 | 8,154 | 9,103 |
| JUD-01 Judge A | 1 | `google/gemini-helium` | COMPLETED | 09:48:31 | 31.27 s | 5,862 | 5,328 | 11,190 |
| JUD-02 Judge B | 1 | `moonshotai/kimi-k3.2-flash` | **FAILED** | 09:49:02 | 0.46 s | not recorded | not recorded | not recorded |
| JUD-03 Judge C | 1 | `minimax/minimax-m4` | COMPLETED | 09:49:03 | 17.56 s | 5,397 | 821 | 6,218 |
| JUD-02 Judge B | 2 | `moonshotai/kimi-k3.2-flash` | COMPLETED | 10:05:52 | 101.07 s | 5,617 | 14,560 | 20,177 |

Each duration is the time from `started_at` to `completed_at`, so it includes validation. The application does not record the cost.

## 2. Judge B's failed first attempt

- Attempt 1 ended as `FAILED` with error code `PROVIDER_ERROR` and the message "The provider rate limit was exceeded." The provider was Moonshot AI. It produced no output and no verdict.
- The run therefore became `INCOMPLETE` at 09:49:20 UTC. The six completed results were kept.
- Before the retry, one small test call to the same model, outside the run, returned valid output. It used no case material, and it is not part of the run's records.
- The user authorised one retry. Attempt 2 used the same model and completed at 10:07:33 UTC.
- Both attempts are kept in the audit trail. Judge B has no attempts left in this run.

## 3. Verdicts

**JUD-01 Judge A: Duty and Right (Kant-inspired)**
Verdict: NOT JUSTIFIED

**JUD-02 Judge B: Harm and Liberty (Mill-inspired)**
Verdict: JUSTIFIED (attempt 2)

**JUD-03 Judge C: Power and Responsibility (Arendt-inspired)**
Verdict: NOT JUSTIFIED

These are separate, independent outputs. They are not combined, and none of them is a final human judgment. The final judgment stays with the human.

## 4. What this run does not show

- That the arguments and judgments are factually correct: the content has not been reviewed by a human.
- That the difference between models explains any difference between verdicts: this is one run.
- That concurrent live calls or a public deployment work.
