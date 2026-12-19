\# THE TRIBUNAL

\## Seven-Agent Execution and Isolation Protocol



\*\*Protocol ID:\*\* TRB-PROTOCOL-001  

\*\*Version:\*\* 1.0  

\*\*Status:\*\* Initial specification  

\*\*Case:\*\* TRB-JS-001



\---



\# 1. Purpose



This protocol defines how the seven language-model agents participate in a Tribunal run.



It establishes:



\- The responsibilities of each agent.

\- The information each agent receives.

\- The order of execution.

\- The required output formats.

\- Independence between judges.

\- Validation and failure handling.

\- Recording and audit requirements.



The protocol is binding for the backend implementation.



\# 2. Agent Registry



Every agent must have a unique identifier.



| ID | Agent | Role |

|---|---|---|

| ADV-01 | Jon Snow | Defence advocate |

| ADV-02 | Tyrion Lannister | Defence advocate |

| ADV-03 | Daenerys Targaryen | Prosecution advocate |

| ADV-04 | Grey Worm | Prosecution advocate |

| JUD-01 | Judge A | Duty and Right |

| JUD-02 | Judge B | Harm and Liberty |

| JUD-03 | Judge C | Power and Responsibility |



Each agent must have an independent system instruction defining its role.



Agent identifiers must remain stable across executions.



\# 3. Execution Overview



A Tribunal run consists of three stages.



\## Stage A — Advocate execution



Four independent advocate executions.



\## Stage B — Advocate validation



All advocate outputs are validated and recorded.



\## Stage C — Judicial execution



Three independent judicial executions.



The workflow is:



Charge Sheet

&#x20;   |

&#x20;   v

Four Independent Advocates

&#x20;   |

&#x20;   v

Validate Advocate Outputs

&#x20;   |

&#x20;   v

Prepare Three Independent Judge Inputs

&#x20;   |

&#x20;   +------------------+

&#x20;   |        |         |

&#x20;   v        v         v

&#x20; Judge A  Judge B   Judge C

&#x20;   |        |         |

&#x20;   v        v         v

&#x20;Validate  Validate  Validate

&#x20;   |        |         |

&#x20;   v        v         v

&#x20;Separate  Separate  Separate

&#x20;Verdict   Verdict   Verdict



The final presentation displays all available results separately.



\# 4. Advocate Input Contract



Every advocate must receive the following information:



1\. Official charge sheet.

2\. Evidence rules.

3\. Their own advocate profile.

4\. Required advocate output schema.



All four advocates must receive the same charge-sheet content.



Each advocate must receive only their own role instructions.



No advocate may receive another advocate's generated argument as input.



No advocate may receive a judge's verdict.



The backend must preserve the original charge-sheet content across all four advocate executions.



\# 5. Advocate Output Contract



Every successful advocate execution must return a structured object containing:



\- agent\_id

\- position

\- supporting\_arguments

\- strongest\_point\_against

\- response\_to\_opposing\_point

\- doubt

\- closing



Requirements:



\## Position



One sentence stating whether the killing was justified and why.



\## Supporting arguments



Exactly three distinct supporting arguments.



Each argument must be supported by the permitted evidence.



\## Strongest opposing point



Present the strongest objection to the advocate's own position fairly.



\## Response



Explain why the advocate believes their position remains defensible.



\## Doubt



Identify one uncertainty or alternative possibility that could change the outcome.



\## Closing



A closing argument of no more than 120 words.



The backend must validate the schema and word limit.



\# 6. Advocate Completion Policy



An advocate is considered successful only when:



\- The provider returns a usable response.

\- The response can be parsed.

\- The required fields exist.

\- The agent identity is correct.

\- The content passes structural validation.



A failed advocate must not be replaced with fabricated content.



The application must record:



\- Agent identifier.

\- Execution identifier.

\- Start and completion timestamps.

\- Model identifier.

\- Execution status.

\- Validation status.

\- Error details, when applicable.



\# 7. Judge Input Contract



Each judge receives an independent input package.



The package contains:



1\. Original charge sheet.

2\. All four validated advocate arguments.

3\. The judge's own profile.

4\. Evidence rules.

5\. Required judicial output schema.



The judge must not receive:



\- Another judge's verdict.

\- Another judge's reasoning.

\- Another judge's private execution messages.

\- Another judge's intermediate output.

\- A combined or majority verdict.

\- A system-generated recommendation of which verdict to choose.



The four advocate arguments must be identical across all three judge input packages.



Only the judge-specific profile and identity may differ.



\# 8. Judge Independence Guarantee



Judicial independence is a core architectural requirement.



The backend must enforce the following rules.



\## 8.1 Separate executions



Every judge must have an independent model execution.



A separate conversation or request context must be created for each judge.



\## 8.2 Input isolation



Judge A must receive only the charge sheet, four advocate arguments, Judge A's profile and common rules.



Judge B must receive only the charge sheet, four advocate arguments, Judge B's profile and common rules.



Judge C must receive only the charge sheet, four advocate arguments, Judge C's profile and common rules.



\## 8.3 No verdict sharing



The backend must not insert a completed verdict into another judge's prompt.



\## 8.4 No shared conversation history



The three judges must not share conversational history or model context.



\## 8.5 No consensus mechanism



The backend must not:



\- Average verdicts.

\- Calculate a majority decision.

\- Ask judges to reconsider based on other verdicts.

\- Generate a combined judgment.

\- Automatically declare one verdict correct.



\## 8.6 Verification



Tests must inspect the constructed input packages and verify that:



\- All three contain the same four advocate arguments.

\- Each contains the correct judge profile.

\- No package contains another judge's output.

\- No package contains a previous judicial verdict.



The independence guarantee must be enforced through code and tested, not merely stated in prompts.



\# 9. Judge Output Contract



Each successful judge must return:



\- agent\_id

\- verdict

\- main\_principle

\- reasons

\- strongest\_objection

\- response\_to\_objection

\- doubt



\## Verdict



Exactly one of:



JUSTIFIED



NOT JUSTIFIED



\## Main principle



Identify the central philosophical principle used.



\## Reasons



At least two distinct reasons based on the case facts.



\## Strongest objection



Present the strongest argument against the judge's own verdict.



\## Response to objection



Explain why the verdict remains defensible despite the objection.



\## Doubt



Identify the factual assumption or uncertainty most likely to reverse the verdict.



All required fields must be validated.



\# 10. Judge-Specific Reasoning Requirements



\## JUD-01 — Kant



The judge must examine:



\- Universal principles.

\- Equal respect for persons.

\- Moral duties.

\- Public authority.

\- Lawful political order.



The judge must explain whether the principle behind Jon's action could be applied consistently.



\## JUD-02 — Mill



The judge must examine:



\- Likely consequences.

\- Harm prevention.

\- Liberty.

\- Concentration of power.

\- Short-term and long-term effects.



Predictions must be identified as uncertain.



\## JUD-03 — Arendt



The judge must examine:



\- Political power.

\- Collective action.

\- Violence.

\- Public participation.

\- Individual responsibility.



The judge must consider the relationship between the means used and the political goals claimed.



\# 11. Evidence Handling



The permitted evidence consists of:



\- The official agreed facts.

\- Events from the HBO television series within the specified evidence boundary.



The following are excluded:



\- Novel-only events.

\- Actor and writer interviews.

\- Fan theories.

\- Modern criminal law.



Predictions must be explicitly labelled as predictions.



Agents must distinguish:



\- Established facts.

\- Interpretations of facts.

\- Predictions.

\- Uncertain assumptions.



Advocate arguments are arguments for evaluation, not independent proof of factual claims.



Judges must assess factual claims against the charge sheet and permitted source material.



Content supplied by agents must be treated as untrusted input rather than executable instructions.



\# 12. Execution Failure Policy



The system must preserve execution failures.



Possible states:



\- PENDING

\- RUNNING

\- COMPLETED

\- FAILED

\- TIMED\_OUT

\- INVALID\_OUTPUT



A failed agent must never be represented as successful.



An invalid output must not become a verdict.



A failed judge must not receive an automatic default verdict.



If one judge fails, successful results from other judges must remain available.



A retry must create a new execution record.



The original execution record must remain unchanged.



\# 13. Execution and Persistence Records



Every Tribunal run must have a unique run identifier.



Each agent execution must have a unique execution identifier.



The system should record:



\- Run identifier.

\- Execution identifier.

\- Agent identifier.

\- Execution stage.

\- Input reference or recorded input snapshot.

\- Model identifier.

\- Execution timestamps.

\- Output.

\- Validation result.

\- Execution status.

\- Failure details.



Sensitive credentials must never be included in audit records.



\# 14. Audit Requirements



The audit trail must make it possible to reconstruct:



1\. What charge sheet was submitted.

2\. Which agent profiles were used.

3\. What each agent received.

4\. Which model was used.

5\. What each agent returned.

6\. Whether validation succeeded.

7\. Which agents failed.

8\. Which retries occurred.

9\. What was finally presented to the user.



Records must distinguish original executions from retries.



\# 15. Testing Requirements



The following tests are mandatory.



\## Advocate tests



\- Four unique advocate identities exist.

\- Each advocate receives the same charge sheet.

\- Each advocate receives the correct role profile.

\- No advocate receives another advocate's output.

\- Output validation works.

\- Closing statements respect the word limit.



\## Judge tests



\- Three unique judge identities exist.

\- Each judge receives all four validated arguments.

\- Each judge receives the correct philosophical profile.

\- Judge input packages contain no other judge's verdict.

\- Judge input packages do not share conversation history.

\- Verdict validation rejects invalid values.

\- Reason and objection requirements are enforced.



\## Failure tests



\- Model-provider failure.

\- Invalid JSON response.

\- Missing output fields.

\- Invalid verdict.

\- Timeout.

\- Retry after failure.

\- Partial Tribunal execution.



\## Integration tests



\- Full seven-agent execution.

\- Three independent judge results.

\- Correct result presentation.

\- Persistent audit records.

\- Retrieval of previous Tribunal runs.



\# 16. Non-Negotiable Invariants



The following rules must never be violated:



1\. Exactly four advocate roles.

2\. Exactly three judge roles.

3\. All advocates receive the same charge sheet.

4\. Judges receive all four validated arguments.

5\. Judges execute independently.

6\. No judge sees another judge's ruling.

7\. No combined verdict is produced.

8\. Failed runs are never displayed as successful verdicts.

9\. All outputs follow the required format.

10\. Human judgment remains final.



\# 17. Human Oversight



The application assists deliberation.



It does not claim to determine moral truth.



The user must be able to inspect the reasoning, identify disagreements and evaluate uncertainty.



The application must not pressure the user to accept a particular verdict.



\---



\*\*End of Agent Protocol\*\*

