# Stage A: Live Judge Verification

**Project ID:** TRB-JS-001
**Verification date:** 25 December 2026, 11:16 to 11:19 UTC
**Technical result:** Passed. All three judges passed every automated check.
**Content review:** Five observations need follow-up (section 9).

## 1. Objective and scope

Stage A checked whether the three independent judge agents work against the real model provider. It is part of the verification required by ADR-007 (`specification/DECISIONS.md`).

**In scope**

- Real OpenRouter requests through the application's own judge stage, executor and provider adapter.
- Acceptance of the strict JSON Schema request, and local validation of each response.
- Storage of each input and output, and identical case material for all three judges.
- Response time, token use and cost.

**Out of scope**

- Live advocate agents and a full seven-agent run.
- PostgreSQL or Supabase, the web API, the frontend and deployment.

The advocate arguments were **hand-written samples, not model output**. Section 11 explains what this means for the result.

## 2. Configuration

| Item | Value |
|---|---|
| Requested model | `qwen/qwen4-35b-a3b` |
| Served model (all three calls) | `qwen/qwen4-35b-a3b` |
| Upstream provider (all three calls) | Venice |
| Provider preferences | `require_parameters: true`, `allow_fallbacks: false` |
| Reasoning and output-token limits | None sent |
| Timeout per request | 120 seconds |
| Judge prompt version | 1.0.0 |
| Verification script | `backend/scripts/verify_live_judges.py` |
| Database | Temporary local SQLite, created for the run |

The script was committed as `388ff81` before the run. The evidence files do not themselves record a commit or prompt version.

## 3. Calls made

Three real API calls were completed, one after another, in the order JUD-01, JUD-02, JUD-03. The limit was three. Each judge used one call, none was retried, and the run finished with status `COMPLETED`.

| Judge | Started (UTC) | HTTP status | Finish reason | Generation ID |
|---|---|---|---|---|
| JUD-01 | 11:16:24 | 200 | `stop` | `gen-1798197384-vBfzRk3jBtZtp2RENwCo` |
| JUD-02 | 11:17:02 | 200 | `stop` | `gen-1798197422-87jVP7ImGL2cgqU8GZvP` |
| JUD-03 | 11:17:59 | 200 | `stop` | `gen-1798197479-k7VSLWcbMS7foOoktOtl` |

Start times are derived from the timestamps inside the generation IDs.

## 4. Individual judge results

| Judge | Framework | Verdict | Latency | Technical checks |
|---|---|---|---|---|
| JUD-01 (Judge A) | Kant-inspired: Duty and Right | NOT JUSTIFIED | 38.41 s | 11 of 11 passed |
| JUD-02 (Judge B) | Mill-inspired: Harm and Liberty | JUSTIFIED | 57.56 s | 11 of 11 passed |
| JUD-03 (Judge C) | Arendt-inspired: Power and Responsibility | NOT JUSTIFIED | 81.38 s | 11 of 11 passed |

**Verdict distribution:** two NOT JUSTIFIED, one JUSTIFIED.

This is only a count of three separate verdicts. It is not a majority, combined or winning verdict, and the project does not produce one. The human keeps the final judgment.

## 5. Token use

| Judge | Input | Output | Of which reasoning | Total |
|---|---|---|---|---|
| JUD-01 | 2,860 | 5,775 | 4,150 | 8,635 |
| JUD-02 | 2,836 | 8,592 | 6,941 | 11,428 |
| JUD-03 | 2,840 | 11,624 | 10,191 | 14,464 |
| **All calls** | **8,536** | **25,991** | **21,282** | **34,527** |

Output includes reasoning, so the total is input plus output. Reasoning made up about 82% of all output tokens (72%, 81% and 88% for the three judges).

## 6. Cost

Costs are the exact values reported by the provider, in US dollars.

| Judge | Reported cost |
|---|---|
| JUD-01 | $0.00092345 |
| JUD-02 | $0.00134552 |
| JUD-03 | $0.00180040 |
| **Combined** | **$0.00406937** |

## 7. Technical checks

Each check passed for all three judges.

| Area | What was confirmed |
|---|---|
| Strict JSON Schema | The request asked for the judge's schema in strict mode, and the endpoint accepted it |
| Response shape | The content was one JSON object with exactly the schema's fields |
| Output validation | The application's own validation accepted the output, including the verdict label and judge identity |
| Stored-output equality | The stored validated output equalled the response |
| Input snapshot | The messages sent equalled the stored input snapshot, and the stored input hash matched |
| Identical user message | All three judges received the same user message, with the same charge sheet and advocate arguments |
| Provider routing | Fallbacks were disabled, the served model matched, and the upstream provider was recorded |
| Completion | HTTP 200 with a normal finish |

While preparing this report, the saved files were checked again. The three call files agree with `report.json`, and each output still passes the application's judge validation. The input-snapshot and identical-message checks could not be repeated, because the files keep their results but not the messages.

This shows that Venice accepted the schema on these calls. It does not show that every provider of this model does.

## 8. Timeout assessment

The timeout is 120 seconds per request. The thresholds were set before the run: up to 60 seconds is adequate, over 60 and up to 100 is marginal, and over 100 is inadequate.

| Judge | Latency | Share of timeout | Assessment |
|---|---|---|---|
| JUD-01 | 38.41 s | 32% | Adequate |
| JUD-02 | 57.56 s | 48% | Adequate |
| JUD-03 | 81.38 s | 68% | **Marginal** |

No call timed out, but JUD-03 left a margin of only 38.62 seconds. In these three calls, latency rose with output length, most of which was reasoning. Longer real advocate arguments, more reasoning or a slower provider could reduce the margin further.

Three calls are too few to establish that 120 seconds is reliable. The timeout should be reviewed with more measurements before the routes that start agent work are enabled. No change to the timeout or reasoning settings has been decided.

## 9. Human-review observations

Technical checks do not show that an output is accurate or well argued. The human review raised these points:

| Judge | Observation | Relevant text |
|---|---|---|
| JUD-02 | **Unintended Chinese characters** in an English response | `response_to_objection`: "mitigate but do not消除 the concern about private judgment" (消除 means "eliminate") |
| JUD-02 | **Insufficiently supported inference** about Jon's readiness to face consequences | `response_to_objection`: "Jon's readiness to face the consequences rather than claim authority" |
| JUD-01 | **Criticism of Tyrion needs supporting examples** | Fifth reason: "a repeated misreader of events" |
| JUD-03 | **Responsibility allocated to civilians needs careful examination** | Sixth reason: "the soldiers and smallfolk who never acted together to stop either — all bear responsibility" |
| JUD-02 | **Incomplete account of an unnamed adviser**, apparently Varys, who was executed and not only arrested | Third reason: "the one who had advised an alternative succession had been arrested for it"; repeated in `response_to_objection`: "her other adviser arrested" |

For context, the sample ADV-02 argument itself concedes that Tyrion "had misjudged events repeatedly", also without examples. JUD-01 may have taken the point from there.

The sample arguments do not mention Varys, so JUD-02 introduced this point itself. Judges may use events from the series within the evidence boundary, so the concern is accuracy, not the use of outside material. In the series, Varys was arrested and then executed before the attack on King's Landing. JUD-02 uses the arrest to support its claim that alternatives to killing were unavailable, so a reviewer should check this against the episode.

The mixed-language text passed every automated check, because validation covers structure and not language. These observations do not change the technical result. No prompt, schema or validation change has been decided.

This section records specific observations. It is not a completed review against the full checklist in `specification/AGENT_PROTOCOL.md`, "Manual semantic verification".

## 10. Conclusion

The three judge agents completed real, strictly structured and locally valid responses from `qwen/qwen4-35b-a3b` through Venice, using the application's own judge code.

Two matters remain open: JUD-03's marginal latency (section 8) and the content observations (section 9).

## 11. Limitations

- **No live advocates.** The four advocate arguments were hand-written samples, not real live advocate outputs. Stage A therefore **does not establish full seven-agent integration**, or that a live advocate output is valid (ADR-007, item 3).
- **Small sample.** Each judge ran once, with one set of arguments. The verdicts and timings may differ on another run.
- **One upstream provider.** Only Venice was observed.
- **Sequential calls.** The application can run the judges concurrently, which was not tested live.
- **Local database only.** PostgreSQL and Supabase were not used in the live run.
- **No deployment.** The web application was not started, and the routes that start agent work remain unregistered.

A live run with four advocates and three judges (Stage B) needs separate human approval.

## 12. Evidence

The four original JSON files are preserved outside the repository, unaltered, in:

`C:\Users\DELL\Documents\Tribunal-Stage-A-Results`

| File | Contents | SHA-256 |
|---|---|---|
| `call-1.json` | JUD-01 response record | `be9302eea3c985f51e4ee86bd04e5b62de6f265051d1b2fc77ee3c3d14e9b2f8` |
| `call-2.json` | JUD-02 response record | `055252e0234f54ff83a08ec466552d842cc0c60646347f5c2f3caa98706bb29a` |
| `call-3.json` | JUD-03 response record | `bbf77b9c6ed08a459b28d2c59d06ff4dc9401c5161f5a5528bfc5c584f857ce1` |
| `report.json` | Combined report with all check results | `e20456851b45966aef786a05e55b0e6ebc2ee3f24104e2c00f7d1e2cf11d6a97` |

The hashes were taken when this report was written, so later changes to the files can be detected. The files exist only on that computer and should be backed up.
