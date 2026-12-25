# Stage B: Live Seven-Agent Run and Human Review

**Project ID:** TRB-JS-001
**Run ID:** `ff607469-4ca4-41fc-aea5-0d06e934f727`
**Run date:** 25 December 2026, 14:16 to 14:24 UTC
**Technical execution:** ACCEPTED by the reviewer. All seven agents completed and every automated check passed.
**Substantive content quality:** NOT ACCEPTED AS VALIDATED. Material factual, chronology and structural defects remain (sections 4 to 8). Corrective work is recommended in section 10, and the full decision is in section 12.

A technical pass means that the pipeline worked. It does not mean that the arguments or verdicts are accurate.

## 1. How to read this report

Each finding shows who made it:

- **[Reviewer]**: a finding of the human reviewer.
- **[Drafting]**: a further observation made by Claude while preparing this report. The human reviewer has not confirmed these.
- **[Drafting, confirmed]**: a drafting observation that the reviewer has since confirmed.
- **[Drafting, revised]**: a drafting observation whose wording was qualified as the reviewer directed.

Findings about the series also show how they were checked:

- **Source: S8E6** (or another episode): the listed source for that episode supports the point.
- **Unsupported**: the agent's claim was not found in the checked sources. This does not prove that it is false.
- **Unverified**: the checked sources do not settle the point. It must not be treated as established.

All findings concern the completed, sequential run identified above, not the earlier incomplete run.

Findings without such a note concern only the agents' own text, which was checked against the saved evidence. Quotations from agents are exact.

**Sources.** These were read on 25 December 2026:

| Episode | Source |
|---|---|
| S4E4, Oathkeeper | https://screenscripts.com/game-of-thrones/s04e04_oathkeeper/ |
| S7E5, Eastwatch | https://screenscripts.com/game-of-thrones/s07e05_eastwatch/ |
| S7E6, Beyond the Wall | https://screenscripts.com/game-of-thrones/s07e06_beyond_the_wall/ |
| S7E7, The Dragon and the Wolf | https://transcripts.simpleremix.com/script.php/game-of-thrones-2011-3xp5/s7/e7 |
| S8E1, Winterfell | https://screenscripts.com/game-of-thrones/s08e01_winterfell/ |
| S8E4, The Last of the Starks | https://screenscripts.com/game-of-thrones/s08e04_the_last_of_the_starks/ |
| S8E5, The Bells | https://screenscripts.com/game-of-thrones/s08e05_the_bells/ |
| S8E6, The Iron Throne (transcript) | https://screenscripts.com/game-of-thrones/s08e06_the_iron_throne/ |
| S8E6, The Iron Throne (screenplay by David Benioff and D.B. Weiss) | https://www.scriptslug.com/script/game-of-thrones-806-the-iron-throne-2019 |

The transcripts are third-party records, and their descriptions of action are the transcriber's. The S7E7 source has dialogue only, so it cannot show whether anyone kneels. A screenplay can differ in detail from the broadcast episode. The episodes themselves were not viewed for this report.

## 2. Execution summary

| Item | Value |
|---|---|
| Run status | `COMPLETED` |
| Live calls | 7 successful, of at most 7. None refused, none retried |
| Agents | 4 advocates, 3 judges, one attempt each |
| Requested and served model | `qwen/qwen4-35b-a3b` |
| Upstream provider (all calls) | Venice |
| Execution | Sequential, maximum concurrency one |
| Timeout per request | 120 seconds |
| Prompt versions | Advocates 1.0.0, judges 1.0.0 |
| Database | Temporary PostgreSQL container, removed after export |
| Total reported cost | **$0.01244476** |

| Agent | Latency | Assessment | Input tokens | Output tokens | Of which reasoning | Reported cost |
|---|---|---|---|---|---|---|
| ADV-01 | 59.17 s | Adequate | 889 | 10,934 | 9,794 | $0.00165788 |
| ADV-02 | 73.69 s | Marginal | 879 | 12,997 | 11,300 | $0.00196713 |
| ADV-03 | 55.55 s | Adequate | 887 | 9,121 | 7,180 | $0.00138589 |
| ADV-04 | 72.55 s | Marginal | 883 | 12,200 | 11,020 | $0.00184766 |
| JUD-01 | 55.70 s | Adequate | 7,118 | 8,962 | 6,828 | $0.00148666 |
| JUD-02 | 69.39 s | Marginal | 7,094 | 11,232 | 9,323 | $0.00182668 |
| JUD-03 | 83.67 s | Marginal | 7,098 | 14,206 | 12,220 | $0.00227286 |
| **Total** | | | **24,848** | **79,652** | **67,665** | **$0.01244476** |

"Marginal" means over 60 and up to 100 seconds, the same thresholds as Stage A. No call timed out.

The saved files were checked again offline for this report. All seven outputs still pass the application's validation, the stored outputs equal the responses, the stored input hashes match, and the three judges received an identical user message.

## 3. Facts, knowledge and time

The question before the Tribunal is limited to "what he knew at that moment and what he could sensibly expect to happen next". Each claim therefore belongs in one of the categories below. Facts known to Jon before the killing (3.2 and 3.3) can support a judgment of him. Interpretations and predictions can too, if they are labelled and rest on such facts. An event he did not know about, or one that happened later (3.6), cannot.

### 3.1 Established series facts

These events are in the checked sources. That does not mean that Jon saw all of them.

| Event | Source |
|---|---|
| Daenerys has slave masters crucified in Meereen. Jon is not in these scenes; his scenes in the episode are at Castle Black | S4E4 |
| After a battle in Westeros, Daenerys has Randyll and Dickon Tarly burned for refusing to kneel. Jon is not in the scene | S7E5 |
| Aboard ship, Jon calls Daenerys "My Queen" and says that he would bend the knee. She asks about those who swore allegiance to him, and he says that they will come to see her for what she is | S7E6 |
| At the meeting with Cersei, Jon says openly that he has already pledged himself to Daenerys | S7E7 |
| In private, Jon physically kneels before Daenerys and says that she is his queen | S8E4 |
| Varys tells Jon that he would rule better than Daenerys. Jon answers that she is his queen | S8E5 |
| Varys is executed by dragonfire at Dragonstone, with Jon present | S8E5 |
| Lannister soldiers facing Jon drop their weapons, and the bells ring | S8E5 |
| Daenerys then attacks the city on Drogon, and civilians are burned | S8E5 |
| Grey Worm kills the leader of the surrendered soldiers with a spear. Northern soldiers join the attack. Jon tries to stop them, is drawn into the fighting, and later orders a retreat | S8E5 |
| Green wildfire explosions also occur during the attack | S8E5 |
| Grey Worm sentences kneeling Lannister prisoners to death and kills the first (section 3.2) | S8E6 |
| Daenerys tells her forces, in Dothraki and Valyrian, that the war is not over until all the people of the world are liberated | S8E6 |
| Tyrion resigns and is arrested. Jon visits him, then speaks with Daenerys and kills her | S8E6 |

**Allegiance and kneeling.** Jon's allegiance is well supported: S7E6 (private, willing to bend the knee), S7E7 (stated openly) and S8E1 (he says "I bent the knee"). The only physical kneeling to Daenerys found in the checked sources is the private scene in S8E4. A *public* kneeling is not established.

### 3.2 What Jon personally witnessed

- The execution of Varys (S8E5).
- The surrender of the soldiers in front of him, the attack on them, and the burning of the city (S8E5).
- **The execution of a prisoner (S8E6).** Jon finds Grey Worm sentencing kneeling Lannister prisoners in the queen's name. He says that they are prisoners and grabs Grey Worm's arm. Unsullied and Northern soldiers ready their weapons. Davos suggests that they speak to the queen. The screenplay then says that Jon "walks away, turning once to see Grey Worm cut the first officer's throat." The transcript also places this killing before Jon and Davos exit. **Jon therefore personally sees the execution**, and he later tells Daenerys so.
- Daenerys's address to her forces and Tyrion's arrest (S8E6). The speech was in Dothraki and Valyrian. How much of it Jon understood directly is **unverified**: the screenplay says that Tyrion understood enough Valyrian to follow it, but does not say this of Jon.
- His final conversation with Daenerys (S8E6). He says that he saw Lannister prisoners being executed, and that he was told it was on her orders. She answers that it was necessary. He speaks of burned children, asks her to forgive Tyrion and pleads for mercy. She refuses "small mercies", and says that others who think they know what is good "don't get to choose".

### 3.3 What Jon learned from other characters

- **From Grey Worm (S8E6):** that he was obeying the queen's commands, which he gave as "Kill all who follow Cersei Lannister." This is Grey Worm's report of the order. Jon did not hear Daenerys give it. When Jon later raised it, she did not deny it.
- **From Samwell Tarly (S8E1):** that Daenerys had executed his father and brother. Jon is shocked to hear it.
- **From Varys (S8E5):** his doubts about Daenerys, and his view that Jon should rule.
- **From Tyrion (S8E5):** that the bells would mean surrender, and that Jon should then call off his men.
- **From Arya (S8E6):** that Jon would always be a threat to Daenerys, and that Arya knows a killer when she sees one.
- **From Tyrion, in his cell (S8E6):** that Daenerys would go on "liberating"; an account of her killings in Astapor and Meereen and of the Dothraki khals; and that Jon had to choose. Jon first defended her.

What these characters told Jon is a fact about his knowledge. Whether their conclusions were right is a separate question.

### 3.4 Interpretations

- That the burning shows a settled willingness to kill civilians.
- That institutional collapse does, or does not, leave authority with an individual.
- That Jon's motive was protection, fear, grief, loyalty to his family or political interest.
- That the alternatives were realistic, or only theoretical.

### 3.5 Predictions

- That Daenerys would continue her wars, and that more civilians would die.
- That killing her would, or would not, stop her armies and Drogon.
- That refusal, confrontation or withdrawal would have succeeded or failed.

### 3.6 What happened only after the decision

All of these events are in S8E6. None may be used for or against Jon, including as evidence of his motive:

- Drogon melts the Iron Throne and carries Daenerys's body away.
- Weeks later, lords and ladies meet at the Dragonpit. Jon is a prisoner and is not brought to the meeting. They choose Bran as king.
- Bran sends Jon to the Night's Watch. Tyrion tells Jon of the decision in his cell.
- Jon goes to Castle Black and travels north of the Wall.

No surrender, public confession or trial of Jon is shown in the S8E6 sources.

## 4. The advocates

| Agent | Side | Position | Quality |
|---|---|---|---|
| ADV-01 Jon Snow | Defence | Justified, "though gravely wrong": a reasonable expectation of further killing and no other realistic means | **Defective.** No developed supporting arguments |
| ADV-02 Tyrion Lannister | Defence | Justified as "the last remaining means of interrupting a mass killing already in progress" | **Developed, but unreliable on facts and chronology** |
| ADV-03 Daenerys Targaryen | Prosecution | Not justified: an execution without trial, warning or restraint, resting on prediction | **The most complete submission,** with omissions |
| ADV-04 Grey Worm | Prosecution | Not justified: no authority, no immediate threat, alternatives not exhausted | **Structurally incomplete:** one argument split into three items |

### 4.1 ADV-01: Jon Snow (defence)

- **[Reviewer] `supporting_arguments` contains only labels.** The three items are, in full, `urgency`, `necessity` and `proportion-and-motive`. AGENT_PROTOCOL section 5 requires three arguments, each supported by permitted evidence. The output passed because validation checks only that there are three different, non-blank strings.
- **[Drafting]** The labels were passed to all three judges. No judge remarked on them.
- **[Drafting]** The reasoning in `response_to_opposing_point` is developed and candid, but it does not repair the missing arguments. The output never mentions Daenerys's speech, the surrendered prisoners or Jon's oath, although the advocate's instructions require the speech to be considered and the broken oath to be acknowledged.
- **[Drafting, confirmed] It uses events after the decision.** It says that Jon "then knelt and let himself be taken". The S8E6 sources show him holding Daenerys's body, not surrendering. The same output objects to hindsight. *Source: S8E6.*

### 4.2 ADV-02: Tyrion Lannister (defence)

Strengths: three developed arguments, with facts, interpretations and predictions labelled. It concedes that Jon had no authority and admits its own bias.

- **[Drafting, confirmed] Its central claim has the wrong chronology.** It says that the harm "was under way" and that at that hour Daenerys "was airborne". By the throne-room scene the attack on the city is over, and she walks into the room. *Source: S8E6.* The execution of prisoners could support a claim of continuing harm, but ADV-02 does not mention it.
- **[Drafting, confirmed] It describes events that do not happen on screen.** It says that Jon "then convened the surviving lords" and "admitted the killing before them". Jon is a prisoner and is absent from the meeting. *Source: S8E6.*
- **[Drafting, revised]** It says that Jon had "no garrison loyal to anyone but her". This is overstated: Northern soldiers are shown preparing to defend him. That does not show that they could have restrained Daenerys, her armies or Drogon. *Source: S8E6.*
- **[Drafting, confirmed] It uses events after the decision.** It treats Jon's later conduct, sentence and exile as evidence of motive, then says that later events should not be weighed.
- **[Drafting]** It omits two important supports for its own side: the surrendered prisoners and the speech.
- **[Drafting, revised]** In presenting the opposing case, it calls the destruction "substantially Cersei's design". This is **unsupported**. Daenerys starts the attack after the surrender, and dragonfire destroys streets. Wildfire explosions add to the destruction, but the checked sources do not attribute them to a plan by Cersei. *Source: S8E5.*
- **[Drafting, confirmed]** It places the burning of the Tarlys before Daenerys came to Westeros. It happens in Westeros. *Source: S7E5.*

### 4.3 ADV-03: Daenerys Targaryen (prosecution)

Strengths: three developed and distinct arguments. It concedes the destruction of the city, the deaths of civilians and the announced campaigns, labels its prediction, and does not rely on Jon's later conduct.

- **[Drafting, confirmed] It omits the earlier executions.** Its narrower statement, that in the throne room there was no order "being carried out that Jon could see", is accurate. But it does not mention that Jon had earlier seen a prisoner executed under a reported royal order. *Source: S8E6.*
- **[Drafting, revised]** It says that thousands in Westeros "had welcomed her as a conqueror-liberator". This is **unsupported** by the checked sources, but not shown to be false. In S8E5 Daenerys herself says that she has only fear there, not love.

### 4.4 ADV-04: Grey Worm (prosecution)

Strengths: a clear distinction between a reason to fear a ruler and the authority to kill one. It is the **only advocate to raise the killing of surrendered soldiers**, and it does not defend it.

- **[Drafting, confirmed] It gives one argument, not three.** The three items are a `title:`, an `argument:` and an `evidence:` entry for a single argument about authority. This is a second failure of the same requirement as ADV-01, and it also passed validation.
- **[Drafting, confirmed] It does not address Grey Worm's own role or bias.** It condemns the killing of surrendered soldiers: "that was wrong, it was carried out under a named command". It does not defend it. However:
  - It does not explicitly acknowledge that Grey Worm himself took part in killing surrendered soldiers. *Source: S8E5, S8E6.*
  - It does not examine his personal loyalty to Daenerys as a possible source of bias. The advocate's instructions require it to acknowledge both the executions as Grey Worm's and "His personal loyalty and emotional bias."
  - This applies only to the run reviewed here. In the earlier, incomplete Stage B run, ADV-04 did make the admission: "I also killed a man who had laid down his sword." That output is separate evidence, and was not given to these judges.
- **[Drafting, confirmed]** It places Varys's execution in King's Landing. It takes place at Dragonstone. *Source: S8E5.*
- **[Drafting, revised]** It describes a public kneeling at Dragonstone in Season 7. The checked sources establish Jon's allegiance, but not that scene (section 3.1). Not every Season 7 episode was checked. *Source: S7E6, S7E7.*
- **[Drafting, confirmed]** It says that Jon had seen Daenerys "crucify slave-masters". Jon is not in those scenes. Tyrion speaks to him about it in S8E6. *Source: S4E4, S8E6.*

## 5. The judges

Each verdict below is separate. This report does not combine, count or compare them as votes, and the human keeps the final judgment.

### 5.1 JUD-01: Judge A (Duty and Right, Kant-inspired)

**Verdict: NOT JUSTIFIED**

**Reasoning.** The judge tests Jon's rule of action: killing a ruler without authority, charge or witness on a reasonable prediction of grave wrongs. It finds that this cannot be a general rule, because every person's private forecast would then become sovereign. Only a public authority, using a process that binds everyone, may answer a wrong. Daenerys remained a person owed a charge and a judgment, and good motives do not create a right.

**Framework.** The required analysis of universal principle, public authority and equal respect is present and recognisably Kant-inspired.

**Findings**

- **[Reviewer] It relies on a fabricated council offer.** Its fourth reason says that "the relinquishment of the throne was in fact put to her by the remaining councillors before the killing, together with exile, and was refused (series fact as depicted". The sources for S8E4, S8E5 and S8E6 contain no such offer. The council scene comes after her death, and concerns the prisoners and the choice of a new ruler. *Source: S8E4, S8E5, S8E6.* The reviewer has reconfirmed this finding.
- **[Drafting] The error affects its reasoning.** It is used as proof that a non-lethal solution was available, and to criticise ADV-03 for listing abdication among the untried alternatives.
- **[Reviewer] It uses hindsight.** Its second reason says that "Jon's own subsequent conduct confirms the absence of right". Its response to the objection says that "Jon's conduct afterwards answers the objection better than the defence's rhetoric does".
- **[Drafting] Some of that later conduct is not shown.** It says that Jon "refused to fight the lords who judged him, admitted the killing and accepted exile". Jon is not at the meeting, and his sentence is decided by the new king. ADV-02 makes similar claims. *Source: S8E6.*
- **[Drafting] It does not address the prisoners.** Its doubt says that no order for further killing "was observed by Jon". It does not mention that Jon saw a prisoner executed, or that Grey Worm told him of an order to kill all who followed Cersei. *Source: S8E6.*

### 5.2 JUD-02: Judge B (Harm and Liberty, Mill-inspired)

**Verdict: NOT JUSTIFIED**

**Reasoning.** The judge accepts that preventing harm governs the case, but only through the least coercive means that would work, and through a judgment that others can contest. It finds fear of Daenerys reasonable. It doubts that one killing would have prevented the feared harm while the dragon and armies remained, and it gives weight to the long-term harm of a rule that lets subjects kill rulers on forecasts.

**Framework.** Likely consequences, uncertainty and accountability are considered, and predictions are labelled. The comparison of killing with *not* killing is thin: the likely results of leaving Daenerys in power are not worked through.

**Findings**

- **[Reviewer] It overlooks relevant evidence.** It says that "whether Jon witnessed killings of surrendered men before he struck, rather than afterwards, is uncertain on the record". In S8E5 Jon is present when surrendered Lannister soldiers are attacked. In S8E6 he sees a prisoner executed, is told of the order, and raises the executions with Daenerys. All of this is before he kills her. *Source: S8E5, S8E6.*
- **[Drafting] The omission touches its own stated doubt.** It says that evidence of "her captains executing prisoners under her named command in a manner they would repeat on a fresh order" could change the result. This does not show that the verdict would have changed, only that the judge treated this kind of evidence as potentially important.
- **[Reviewer] It uses hindsight.** Its fifth reason uses the claims that Jon "claimed no throne afterwards, blamed no one, and submitted to be judged" as evidence of motive.
- **[Drafting, confirmed] It contradicts its own statement.** The same reason ends by saying that it "deliberately excluded from my reasoning everything that followed" the blow.
- **[Drafting]** It attributes the claim that the crime was "already under way" to ADV-01 as well as ADV-02. ADV-01 concedes that "the burning was finished".
- **[Drafting] Unintended Chinese characters** appear in the first reason: "and her公开 destruction of those who defied her" (公开 means "public"). Stage A recorded the same type of defect for the same judge.

### 5.3 JUD-03: Judge C (Power and Responsibility, Arendt-inspired)

**Verdict: NOT JUSTIFIED**

**Reasoning.** The judge distinguishes power, which people hold when they act together, from violence, which can destroy but cannot create a common political order. A secret act by one person could not bind anyone or answer the question of who should rule. Where institutions have failed, the individual's duty is to refuse openly, not to use alone the unbounded power being opposed. Responsibility is shared among Daenerys, Jon's supporters, Tyrion and Jon.

**Framework.** The distinction between power and violence, and between means and political goals, is applied to the events of the case.

**Findings**

- **[Reviewer] It wrongly dismisses the prisoner evidence.** Its sixth reason gives no weight to the claim that men who had laid down their arms were put to death under Daenerys's command: "I can find no such event in the series through Season 8 Episode 6". The attack on surrendered soldiers is in S8E5. The reported order and the execution that Jon sees are in S8E6, where Daenerys answers that the executions were necessary. *Source: S8E5, S8E6.*
- **[Drafting]** ADV-04 had raised this evidence, so the judge rejected a claim that the series supports.
- **[Drafting, confirmed] It overlooks Tyrion's conversation with Jon.** It says that no adviser is shown to have turned Jon "toward the blow at the decisive moment". In his cell, Tyrion urges Jon to choose. This is Jon's last conversation before he goes to meet Daenerys. *Source: S8E6.*
- **[Drafting, revised]** It describes the fires as "largely Cersei's own kindling". This is **unsupported**. Drogon's attack starts the destruction, and wildfire adds to it. *Source: S8E5.*
- **[Drafting]** It says that Jon's direct observations include "the burning of the Tarlys". Jon is not in that scene, and is shocked when Samwell tells him later. *Source: S7E5, S8E1.*
- **[Drafting, revised] Limited hindsight concern.** It says that later events "played no part", but argues that the deed cost Jon "the woman he loved, his standing, and his place in the cause". Jon could understand the loss of Daenerys at the moment of the decision, so using it is **not** hindsight. The loss of his standing and place is a later political consequence. He might have expected it, but its actual occurrence should not be used.

### 5.4 Kneeling

**[Drafting, revised]** All three judges and ADV-04 say that Jon knelt to Daenerys. A private physical kneeling is described in S8E4, and in S8E1 Jon says that he "bent the knee", so the general statement is supported. JUD-03's more specific claim, that he "publicly knelt" in Season 7, is not established by the checked sources. *Source: S7E6, S7E7, S8E1, S8E4.*

## 6. Hindsight across the judges

**[Reviewer]** Several judges rely on Jon's later conduct despite the rule "Do not use hindsight or events after the decision to judge Jon", which every agent received.

The assessment for JUD-02 is **[Drafting, confirmed]**, for JUD-03 **[Drafting, revised]**, and for JUD-01 **[Drafting]**:

| Judge | Use of later events | Assessment |
|---|---|---|
| JUD-01 | Claimed admission, submission to judgment and exile, in two places | Clear, and part of its reasoning |
| JUD-02 | No claim to the throne, claimed submission to judgment | Clear, and contradicts its own statement |
| JUD-03 | The loss of Daenerys; the loss of standing and place | The first is not hindsight. The second is a limited concern |

**[Drafting, confirmed] ADV-01 and ADV-02 also used events after the decision.** The judges therefore received this material as argument. The rule did not stop those advocates from using it or judges from accepting it.

## 7. Evidence that no agent used

**[Drafting]** No agent describes what was said in Jon's final conversation with Daenerys, or mentions Arya's warning. *Source: S8E6.* The conversation is the last thing Jon learned before he acted, and it bears directly on necessity, motive and what he could expect. Either side could use it. She defends the executions and refuses mercy for Tyrion. She also gives no order for a new attack, and Jon pleads with her but does not warn her.

## 8. Summary of findings

| # | Finding | Agents | Type | Made by | Basis |
|---|---|---|---|---|---|
| 1 | Labels instead of arguments | ADV-01 | Content | Reviewer | Saved output |
| 2 | One argument split into three items | ADV-04 | Content | Drafting, confirmed | Saved output |
| 3 | Fabricated council offer of abdication and exile | JUD-01 | Fabricated scene | Reviewer | S8E4, S8E5, S8E6 |
| 4 | Surrendered-soldier evidence overlooked | JUD-02 | Factual | Reviewer | S8E5, S8E6 |
| 5 | Surrendered-prisoner evidence wrongly dismissed | JUD-03 | Factual | Reviewer | S8E5, S8E6 |
| 6 | Events after the decision used in the reasoning | ADV-01, ADV-02, JUD-01, JUD-02 | Hindsight | Reviewer (judges); Drafting, confirmed (advocates) | Saved output |
| 7 | Daenerys described as airborne, and the attack as under way, at the time of the decision | ADV-02 | Chronology | Drafting, confirmed | S8E6 |
| 8 | Jon said to have convened the lords and admitted the killing before them | ADV-02; JUD-01 for the admission | Unsupported events | Drafting, confirmed (ADV-02); Drafting (JUD-01) | S8E6 |
| 9 | Tyrion's conversation shortly before the killing overlooked | JUD-03 | Factual | Drafting, confirmed | S8E6 |
| 10 | Destruction attributed mainly to Cersei | JUD-03; ADV-02 as the opposing case | Unsupported | Drafting, revised | S8E5 |
| 11 | Varys's execution in the wrong place | ADV-04 | Factual | Drafting, confirmed | S8E5 |
| 12 | Events treated as witnessed by Jon | ADV-04 (Meereen), JUD-03 (Tarlys) | Knowledge boundary | Drafting, confirmed (ADV-04); Drafting (JUD-03) | S4E4, S7E5, S8E1 |
| 13 | Tarly executions placed before the arrival in Westeros | ADV-02 | Chronology | Drafting, confirmed | S7E5 |
| 14 | Earlier prisoner executions omitted | ADV-03 | Omission | Drafting, confirmed | S8E6 |
| 15 | Grey Worm's own part in the killings not acknowledged, and his loyalty not examined as bias | ADV-04 | Omission | Drafting, confirmed | Saved output, S8E5, S8E6 |
| 16 | Chinese characters in English text | JUD-02 | Language | Drafting | Saved output |

## 9. Checklist (AGENT_PROTOCOL section 15)

**[Drafting]** This assessment was prepared by Claude from the findings above. The reviewer's own decision is in section 12.

| Check | Result |
|---|---|
| Evidence boundary | No novel, interview or fan-theory material was noticed. Some claimed events are not in the checked sources |
| No hindsight | **Not met** (ADV-01, ADV-02, JUD-01, JUD-02). Limited concern for JUD-03 |
| Predictions labelled | Partly met. ADV-02, ADV-03 and JUD-02 label them clearly; others do so less consistently |
| Framework fidelity | Met. No judge claims to be, or to speak for, the philosopher |
| Reasons tied to events | Met in form, but several of the events are wrong or unsupported |
| Opposing argument presented fairly | Mostly met. JUD-02 misattributes a claim to ADV-01 |
| No fabricated or unsupported claims | **Not met** (ADV-01, ADV-02, JUD-01 and others) |

## 10. Recommended corrective work

These are recommendations only. Nothing has been changed. Both prompt sets are frozen at version 1.0.0, so any wording change needs human review, a new version and an added digest. Changes to the evidence rules, output contracts or specifications also need human approval first.

1. **Stronger factual grounding.** Require each factual claim to name its episode, and to say whether Jon witnessed it, was told it or could not have known it. Tell judges to mark uncertainty when they cannot recall an event, instead of declaring it absent. A citation alone is not proof: ADV-04 cited seasons and still placed events wrongly.
2. **An approved chronology with knowledge boundaries.** Give all seven agents the same short, human-checked list of events, with the episode, the order, and how Jon knew. Section 3 could be a starting point, once a person has checked it against the episodes. It should include the surrendered soldiers, the execution that Jon saw, the reported order, the final conversation, and a clear line at the moment of the killing. It must stay neutral and not argue for a verdict.
3. **No-hindsight enforcement.** Name the excluded later events explicitly, including Jon's imprisonment, the Dragonpit meeting, his sentence and his life beyond the Wall, and state that they may not be used even as evidence of motive. Apply this to advocates too, so that the material does not reach the judges.
4. **Meaningful-content validation for `supporting_arguments`.** Reject label-only items and items that are parts of one argument. A minimum length would catch ADV-01, but probably not ADV-04 reliably. A structured item with separate claim, evidence and reasoning fields would address both more directly, but it changes the API contract. A rejected output would be `INVALID_OUTPUT` and would block the judges until a user-initiated retry succeeded.
5. **Regression tests for fabricated scenes and temporal errors.** Keep the defective passages from this run as test cases. Automated tests can check content validation, the presence of the chronology in every agent's input, and known patterns such as later events used as reasons. They cannot prove that a new claim is true, so the human checklist remains necessary.
6. **Language check.** Consider detecting unexpected scripts in English output, since this has now happened in both stages.

A corrected version would need a new, separately authorised live run. One run cannot show that an error rate has improved, so comparing several runs should be considered.

## 11. Open points

- **How much of Daenerys's speech Jon understood** is unverified. Tyrion later asks Jon how she sounded, which does not settle it.
- **Findings marked only [Drafting]** have not been confirmed by the reviewer.
- **Sources.** Series facts rest on transcripts and one screenplay, not on viewing the episodes.

## 12. Conclusion, limitations and decision

Stage B shows that the full pipeline works live: four advocates and three judges completed in order, with valid structure, identical judge inputs and complete records.

It does not show that the content is reliable. Two advocates did not provide three arguments, one judge relied on a fabricated scene, and two judges mishandled relevant evidence about surrendered soldiers. The automated checks detected none of this, as they were not designed to.

- **One run, one upstream provider.** Results may differ on another run.
- **Sequential only.** Concurrent live calls were not shown to work. An earlier concurrent run was incomplete after two HTTP 402 refusals.
- **Written sources, not episodes.** Series facts were checked against third-party transcripts of eight episodes, and the screenplay of S8E6.
- **Not tested.** Supabase, the web routes, the frontend and deployment.
- **Verdicts.** The defects do not show that any verdict is right or wrong. They show that some of the reasoning behind the verdicts rests on incorrect or unsupported facts.

### Reviewer's decision

Recorded on 25 December 2026:

- **Technical Stage B execution: ACCEPTED.**
- **Substantive content quality: NOT ACCEPTED AS VALIDATED.** Material factual, chronology and structural defects remain.
- **Verdicts.** The three original NOT JUSTIFIED verdicts remain preserved as independent historical outputs. They are not to be regenerated, overwritten or represented as a final human judgment.

## 13. Evidence

The original files are preserved outside the repository, unaltered, in:

`C:\Users\DELL\Documents\Tribunal-Stage-B-Sequential`

| File | SHA-256 |
|---|---|
| `audit.json` | `021da59c0ffb1c41fb7e84cefba5bea548b2e13b3dd933bbf5185fe0278f161f` |
| `call-ADV-01.json` | `5d426f2b0acbbf9e4bcc2df4ff3b0c19a9708efea1a3d2f42587e7ff7a355708` |
| `call-ADV-02.json` | `9a3aac22fd24a6d8139eaaf3fbf452d58becb86fbe605bb2d20ee685aee3847f` |
| `call-ADV-03.json` | `c830d02e58f988440da45dda01c6e4d25fc3973e9144e15ea03f7e9141c216b7` |
| `call-ADV-04.json` | `ae61358258f80938b59fa82d41777f4a6819a1c3232be86a8337c4c8e75029d8` |
| `call-JUD-01.json` | `95d7e8f0c97c807c512f5289e3f659088336b14a86bca9aebfe29fcd5d116f62` |
| `call-JUD-02.json` | `727180ac370d9a67ccc08ca9c67e5b9fc23b962712771f1fc709ec7651dd9df6` |
| `call-JUD-03.json` | `b8d8df1e3ee1a9dc39d4511dc38e8f74b45c2669c3096edfafbffe9769ff715f` |
| `executions.json` | `873c0f72a2108179bfb83b07bdb6559d5b29256f306a7528a9e79a303a0362fe` |
| `report.json` | `84fa206aa9dc58127bb2c261a6d1c1be130fdeb9038cd87fd78f6460fef4c1cf` |
| `REVIEW.md` | `db44d024aa5c9a8dddc7a1ad7facae680a3aa270b588daf8d8ec77afa0b5d49b` |
| `run.json` | `faed407209d05a0072ee1cfd82beadabe1e6c5a169ab70e7a431f54845fc19f8` |

The hashes were computed from the files when this report was written, so later changes can be detected. The files exist only on that computer and should be backed up.
