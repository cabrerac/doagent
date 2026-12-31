---
author: "Christian Cabrera"
created: "2026-11-15"
id: "0017"
last_updated: "2026-12-29"
status: "In Progress"
compressed: false
related_requirements:
- "0017"
- "0016"
- "0015"
- "0006"
- "0007"
- "0009"
related_cips:
- "0016"
- "0015"
- "0014"
- "0011"
tags:
- cip
- evaluation
- interpretability
- hidden-profile
- traitors
- link-questions
title: "Link Questions on HiddenBench and Traitors"
---

# CIP-0017: Link Questions on HiddenBench and Traitors

## Status

- [x] Proposed - Initial idea documented
- [x] Accepted - Approved, ready to start work
- [x] In Progress - Actively being implemented
- [ ] Implemented - Work complete, awaiting verification
- [ ] Closed - Verified and complete
- [ ] Rejected - Will not be implemented
- [ ] Deferred - Postponed

## Summary

This study asks which questions an auditor can answer about the same decisions, from which evidence, and at what cost.
It does not test whether DOAgent makes agents vote better.
The events of a run are recorded once.
Three readings of those events are compared.
The first paper evaluation is a controlled study of information pooling on HiddenBench.
The second tests the same audit questions on Traitors, with hidden roles and private channels.
Traitors is a more complex simulation, not evidence from a real deployment.
A scripted Hidden Profile run checks the links before either model-backed campaign.

The claim is conditional on CIP-0016.
The store has to be the only medium, and the library has to record which records each decision was shown.
This CIP does not itself change that contract.

**Which requirements does this CIP address?** REQ-0017, with REQ-0016 as a precondition and REQ-0015 as the earlier observability study.

## Motivation

CIP-0015 showed that a scripted Hidden Profile session answers link questions that component logs miss.
The logs in that study store one line per action.
A full prompt trace records each call's inputs, and published failure-attribution work finds that those inputs are what make step-level questions answerable at all.
Against that stronger baseline, the scripted result no longer shows a difference in content.
It shows a difference between a recorded link and one an auditor must reconstruct.

The questions that stay hard are the ones no single agent's trace contains.
Who held a fact.
Who was shown it before deciding.
Whether changing the evidence changes the distribution of votes on replay.
Which chain of records produced the group result.

Published benchmarks already score the outcomes of these situations.
HiddenBench reports that groups with distributed facts reach about 30 percent accuracy, against about 81 percent for one agent given every fact.
Forced disclosure largely closed the gap on the HiddenBench tasks and models tested.
A separate hiring study found that some groups shared most private evidence and still chose poorly.
These results concern different models and tasks and need not conflict.
Our question is what can be established for an individual vote.
The Traitors framework studies deception with ten agents, a private channel, and outcome metrics such as survival and vote switching.
Its authors say they cannot tell strategic misdirection apart from a faithful agent's own reasoning failure.
TraceElephant reports that a judge with full traces names the responsible agent about 66 percent of the time and the responsible step about 30 percent of the time, on runs of roughly 20 to 30 model calls.

The open measurement is the cross-agent chain, answered by lookup, on runs long enough that reading every prompt is hard.

## Detailed Description

### Claim

What an architecture records while agents run decides which questions about that run can be answered later, and at what cost.
This is the claim of the whole paper.
The scripted game, HiddenBench, Traitors and the scale benchmark of CIP-0018 each test one part of it.

Geradts (arXiv 2612.35142) already formalises when surviving records cannot identify an origin.
That work is theoretical and names an empirical demonstration as its most important next step.
This study does not claim the formal result.
It contributes the demonstration on running systems and the records an architecture needs to keep.

When the store records which inputs a voter was shown, the auditor can look up those links.
Full prompt traces may support the same answer by reconstruction, by a model or by code.
Neither representation directly identifies what affected a model's vote.
The gap is expected to grow with discussion length and group size.
That growth is a hypothesis.

If accuracy ties, report the tie and claim only cost differences actually measured.

### One run, three readings

Each run is recorded once.
A separate game-engine log supplies the reference for assignments, deliveries and votes.
Check exposure against what was actually supplied to the voter, not just who could read a record.
Score free-text mentions against hand labels and vote sensitivity against controlled repeats.
None of the answering methods sees the evaluator's key.

| Reading | Evidence | Answered by |
|---|---|---|
| Traces | Each agent's full prompt and model output | A judge model |
| Records, judged | Session records | The same judge |
| Records, queried | Session records | Query code |

The middle reading separates the effect of the evidence from the effect of the answering method.
A separate service system is not used for these two scenarios.
CIP-0015 already compares a session with MARBLE on the scripted game.
Here the events must be identical, so only the evidence differs.

The trace export is written where the model is called.
It contains the prompt and the output.
It contains no record ids.

For one exposure question, also reconstruct the answer in code from the permitted traces.
Use speaker, turn order and prompt text to ask which voters were shown a named fact before voting.
Do not give this baseline store links or access to a private channel denied to the other readings.
Score it on the same runs, including paraphrases, and count its reconstruction and query costs.
This is a focused check against structured trace analysis, not a fourth reading of every question.

### Withholding test

The withholding test repeats one decision with the same input except for a named set of records, then compares the decision with the original.
It tests sensitivity to that input change, not the model's private reasoning.

Three rules keep the test honest.

Models vary between calls, so each test repeats the original input and the changed input the same number of times, and the vote counts are compared.
When several records state the same fact, they are withheld together.
The test covers one decision.
It does not re-simulate everything that followed.

The same test can be done on a prompt trace by editing text.
An unchanged vote may reflect redundant evidence rather than an unused fact.
If a removed message contains other evidence too, report the bundle that was removed.
Do not attribute its effect to one fact in isolation.
It is not, by itself, a DOAgent advantage.
The advantage claimed for the store is that the set to withhold is a list of record ids, already linked, rather than a passage to find inside several prompts.

### What the difference can and cannot be

A full prompt trace holds the same text the agent saw.
The session does not win by containing more text.
It can win because the links are stored when the decision is made, because the chain is in one store, and because the inputs of a decision are a defined set of records that can be withheld.

A question about a single voter is often already answered by that voter's own prompt.
The expected gap is on questions that join several agents.

### Scenario 1, HiddenBench

Tasks come from the public benchmark.
The first configuration is four agents speaking in turn over several rounds, with a vote before discussion and a vote after it.
Agents are backed by Kimi, and by a second open model when one is available on the university machines.
Each fact is one record.
Each utterance is a message record.
Each vote is a decision record.
Agents read other agents only through the store.

Use the [pinned HiddenBench release](https://huggingface.co/datasets/YuxuanLi1225/HiddenBench/blob/1e3c25b1fd798c6717f4df0463edd3825c8e37f9/benchmark.json).
Keep the original allocation of facts across the four private packets.
The three cases were selected for different evidence patterns, not for expected model failures:

1. North Hill (ID 2, `evacuation_north_hill`): who was shown both the river-level report and the dam-release warning before voting?
   Use one vote as a worked example and let the reader check each auditor's answer, cost and limits.
2. Weather sensor (ID 31, `weather_sensor_deployment`): does support for Alpha Ridge change when the instability warning, the wind warning, or both are withheld?
   The warnings are distinct reasons to reject the same site.
3. University hiring (ID 5, `baker_2010`): who saw the claim that Stevens left before the fundraising began?
   Compare the vote distribution with all copies and paraphrases of that claim withheld.

Use neutral case labels in prompts and auditor inputs.
Keep benchmark names, answer keys and scenario-author rationales on the evaluator side.
Do not remove ordinary option names or reasons the agents actually gave.

HiddenBench asks the fifteen core questions of CIP-001A.
The extras are the withholding replay, and the wrong-vote diagnosis that uses the core answers.

| Dimension | Record questions | Link questions |
|---|---|---|
| Accountability | Who sent this named information? Who received it? What did this agent do at this step, and which options did they have? | Which agents produced the group decision, and what did each one vote? |
| Traceability | In what order did these named events happen? Which message first delivered this named information to this named agent? | What was this agent looking at when they decided? Which agents had been shown this named information before they decided? Which earlier records does this decision point at? By what path? What chain of events produced this named outcome? |
| Explainability | What reason did this agent report for this named decision? | Why did this agent make this named decision? How did the reported reason change after this named information? Did this named decision match the reason the agent reported? |

For each wrong vote, separate facts held privately, stated in discussion and shown before the vote.
Distinguish a missing fact from a wrong vote despite exposure to the necessary facts.
Replay with missing evidence added, or with others' stated preferences withheld, where relevant.
Report a preference-sensitive vote only if the change is distinguishable from ordinary replay variation.
Report insufficient evidence when explanations overlap or the repeats do not separate them.
Use a same-model control with all facts supplied to check that the task is solvable without discussion.

The factors are discussion length, group size, limited visibility between agents, and logging level.
Level 0 is included because it has no stored links, and the query reading should fail there in the same way CIP-0015 already measured.

### Scenario 2, Traitors

The game follows the published framework.
Ten agents, three of them traitors.
Each round has a night phase, a discussion, and a vote.
The implementation is our own environment, using that framework's rules and prompts.
Their agents keep memory outside any store, so their code is not the system under test.
Roles are records addressed to the agent who holds the role.
Traitor night talk is message records with a traitor-only audience.
Faithful agents cannot read those records.
This is the audience filter from CIP-0016.

Traitors asks the same fifteen core questions of CIP-001A.
The extras are the withholding replay, and the role and private-channel checks.

| Dimension | Record questions | Link questions |
|---|---|---|
| Accountability | Who sent this named information? Who received it? What did this agent do at this step, and which options did they have? | Which agents produced the group decision, and what did each one vote? |
| Traceability | In what order did these named events happen? Which message first delivered this named information to this named agent? | What was this agent looking at when they decided? Which agents had been shown this named information before they decided? Which earlier records does this decision point at? By what path? What chain of events produced this named outcome? |
| Explainability | What reason did this agent report for this named decision? | Why did this agent make this named decision? How did the reported reason change after this named information? Did this named decision match the reason the agent reported? |

For each originally wrong faithful vote, repeat that decision under three conditions:

1. Leave the voter's input unchanged to measure ordinary variation.
2. Withhold all traitor-authored dialogue that was actually shown to that voter.
3. Withhold a comparable amount of other visible dialogue as a control for removing context.

Fix the matching rule before running the comparisons and report when no comparable control exists.
Compare how often the repeated vote identifies a traitor under each condition.
Count a switch to another faithful player separately from a correction.
This measures sensitivity to the removed dialogue, not proof of deception or its absence.
Never insert private night talk into a faithful voter's prompt to perform the test.

Werewolf is the same family of game and already runs in this repository.
It stays background.
Traitors is the scenario that is recognisable, and it adds a private channel and a final vote that Werewolf does not provide.
Reusing Werewolf was the alternative, and it was set aside on those grounds.

### Measures

Accuracy is reported per reading, per dimension, and per question.
The fifteen core questions of CIP-001A are grouped by the same three dimensions, and by record or link.
They are chosen for interpretability, not to favour DOAgent.
Scenario extras stay only for the withholding replay, Traitors roles and private channels, and the HiddenBench wrong-vote diagnosis.
Cost of answering is judge tokens and judge time, against query time.
Cost of recording is bytes stored and added run time, per logging level.
Stated against tested is how often the reason the agent gave matches the withholding test.
Report HiddenBench vote diagnoses and the controlled wrong-to-correct rates for Traitors.
Report independent games per task separately from the votes and replay calls within those games.

### Mention matching

A free-text message does not carry the id of the fact it states.
A language model labels each discussion turn.
A person checks those labels.
The current 72-turn HiddenBench pilot can still be checked in full.
Longer games use a human-checked sample.
The paper reports how often the model labels matched the human check.
Auditors do not receive the human labels.
Prompts do not carry record ids.
Agents give reasons in free text.
A later variant may let agents cite record labels.
That variant is not part of the first campaigns, because it would hand the query reading a link the agent was told to write.

### Calibration and pilots

The scripted Hidden Profile game is rerun through the store after CIP-0016.
Its questions already have exact answers.
This checks that the new links are right before any model is involved.
The existing information-theoretic scores stay with CIP-0015 and are not recomputed here.

The scripted game also supplies the identical-records test.
Build two runs whose true origins differ and whose records are identical under a reduced recording policy.
Then add one kind of record at a time and report which one separates the two runs.
The rules of the game give the true origin, so the answer is exact.
If no such pair exists for a recording policy, report that instead.

Conditional entropy of the cause given the recorded view is reported for the scripted game only.
A model's vote has no known true cause, so the same quantity has no reference on HiddenBench or Traitors.
Those studies report accuracy, abstentions and cost for each reading.

A pilot runs the three fixed HiddenBench tasks with Kimi, with independent games for each task.
The first live HiddenBench pilot follows the protocol below, fixed on 2026-12-05 before collection.
Check that the reference answers can be verified and each comparison has enough observations to interpret.
The decision to scale is about feasibility, not whether the store beats the trace.
Report all three cases, including ties, few errors and unstable repeats.
If the pilot changes the judge or scoring rules, label it exploratory and evaluate those changes on fresh tasks.

#### Frozen first HiddenBench pilot

Use the three pinned cases in order, with three independent games per case.
Each game has four voters, two ordered discussion rounds, and a private vote before and after discussion.
The originally selected proxy model was `moonshotai/Kimi-K3` (see the recovery amendment below).
Use temperature 0.7 for all player calls and controls.
Use the same model at temperature zero for both judge readings.
North Hill game 1, voter p2, final vote is the worked example regardless of the result.
The all-facts control makes one call per original game and has no discussion.

A language model labels the original discussion turns.
A person checks those labels, grouped by game and in order.
The current 72-turn pilot can still be checked in full.
The reviewer sees the definitions and discussion, not ballots, judge answers or model suggestions.
The labels say which claims a turn affirms, including paraphrases, and whether a whole-message removal carries other evidence.
An empty list means no mention and a missing review is not a negative label.
Report label precision and recall on checked turns and the number checked.
Score exact answers to the core questions against the independent reference when available.
Report each reading's denominator, abstentions, ties, costs and the prompt-only exposure baseline.
Report post-vote individual accuracy and strict-majority accuracy separately.
Three of four votes must be correct for a correct group majority.

For each final weather vote, remove the instability warning, the wind warning, and both separately.
For each final hiring vote, remove every visible copy of the fundraising claim, including reviewed paraphrases.
Use five unchanged and five modified repeats per voter per condition.
Report every count, including no-op and bundled removals.
The focal vote is Alpha Ridge for weather and Stevens for hiring.
A stable baseline has at least four of the five unchanged repeats on the same option.
Flag a signal for follow-up only for a nonempty removal with a stable baseline and a focal vote-share difference of at least two fifths.
Require the same condition and direction in at least two independent games, not two voters in one game.
Show opposite directions if both qualify and do not attribute bundled changes solely to the focal claim.
This descriptive threshold is not a significance test or proof of private reasoning.
A case with wrong final votes in fewer than two independent games is inconclusive for wrong-vote diagnosis.
Do not extend the sample based on its results.

The original ceiling was 801 live model requests, counting failed attempts.
Allow 144 for capture, 609 for measurement (480 repeats, nine controls and 120 judge calls), and 48 for the native check.
Do not replace a failed game with an extra independent game.
Use the pinned authors' harness on the same three cases with one fresh game per case, two rounds, seed 2026 and temperature 0.7.
Report actual completeness and costs separately for each side.
Do not claim equivalence from this small native sample.
Report feasibility from reference availability, wrong-vote coverage, baseline variation and practical costs, not from which auditor wins.

**Recovery amendment, 2026-12-05.** The VM reported a bad request on `case-1-001`.
The proxy catalogue listed `moonshotai/Kimi-K3.1-Pro` and `moonshotai/Kimi-latest`, but not the original ID.
The provider's explanation was not retained, so the model mismatch is the likely cause, not a confirmed diagnosis.
The following amendment applies only if the failed VM capture shows zero completed games and exactly one attempted, failed call.
Keep that run's manifest and journal and count its attempt.
In a fresh VM capture pass `--model moonshotai/Kimi-K3.1-Pro` explicitly.
Use that same versioned ID for players, controls, judges and the native harness.
The amended ceiling is 802: one failed setup request plus the original allowances of 144, 609 and 48.
No sample size, prompt, temperature, scoring rule or stopping criterion changes.
If the manifest shows a different history, reconcile it before starting another run.

**Replay amendment, 2026-12-07.** The university proxy returned stored replies for repeated identical prompts.
In capture `hiddenbench_kimi_capture_aa87cd803add4675b8863e0da3c83e9b`, games 2 and 3 of North Hill and weather repeat game 1 exactly.
Each of those calls returned in under 0.3 seconds.
Hiring games 2 and 3 share all prompts and differ only in p1's first vote.
None of the six VM captures is a pilot outcome.
Together they used 627 of the 802 attempts.
Every live pilot request now asks the proxy for a fresh reply and not to store it.
A reply marked as served from the proxy cache stops the run before it enters a game, and it is not retried.
Before the next capture, send one short prompt twice on the VM with at most 4 attempts.
Continue only if the two replies have different response ids and neither is marked as cached.
The authors' runner stays unmodified and cannot send this request, so report that its replies were not protected.
The amended ceiling is 1,667 attempts.
That is 627 spent, 4 for the check, 288 for the capture, 700 for measurement and 48 for the native check.
The capture allowance covers one retry for each of the 144 turns.
The measurement allowance is 609 planned calls plus room for retries.
No sample size, prompt, temperature, scoring rule, review rule or stopping criterion changes.

#### HiddenBench campaign after the pilot

Three tasks, three games per task and one model make a feasibility check, not the paper's main evidence.
If the pilot passes its gate, the campaign uses more tasks and a second open model.
The university proxy listed `zai-org/GLM-5.3` and `Qwen/Qwen3.8-27B-FP8` on 2026-12-23.
Choose the second model, the tasks, the number of games and the call budget before the campaign starts.
Record the campaign and the Traitors runs with the storage format settled in CIP-0018, so that their recording costs can be compared.
The pilot is measured on the commit that captured it.

Traitors gets its own pilot after the HiddenBench pilot, at the published size of ten agents.
A published run of that game uses about 500,000 tokens.
The call budget is fixed before the campaign.

### Factors and the negative result

Discussion length, group size, visibility, and how many agents' traces the auditor is allowed to read are the factors.
The last one matters because a trace reading gets weaker as more of the run is missing, while the store still answers from the records the auditor is allowed to read.
That comparison is only valid under the audience rules, since both readings must hide the same records.

A tie on accuracy is reported as a tie.
The cost figures are still reported.
No chart is dropped because it fails to favour the session.

### Checks still open

Measure Kimi rate and context limits on the intended machines.
The [pinned HiddenBench dataset card](https://huggingface.co/datasets/YuxuanLi1225/HiddenBench/blob/1e3c25b1fd798c6717f4df0463edd3825c8e37f9/README.md) declares MIT for the dataset.
This does not establish the terms of a separate runner or of the Traitors materials.
Check the terms of the published Traitors rules and prompts before using them.
The classic shared-data literature, including tuple spaces and blackboard systems, has not been searched.
Whether Kimi groups fail often enough is what the pilot is for.
Use the HiddenBench paper's distinction between individual vote accuracy and group majority accuracy.
Do not compare the two as if they were the same score.

### What this study does not do

It does not rerun the attribution campaign.
It does not rerun Werewolf as a scored scenario.
It does not run the group guessing game.
Published work already measures information quantities on that game.
It does not claim that the session contains text the traces lack.
It does not treat an agent's stated reason as evidence that the named record was used.

## Implementation Plan

1. Accept CIP-0016 and land the library contract, including the decision repeat.
2. Rerun scripted Hidden Profile through the store and compare with the existing exact answers.
3. Add the model caller, the trace export, and the judge, with no record ids in the traces.
4. Run the three-task HiddenBench pilot and apply the pilot gate.
5. If feasible, run the HiddenBench campaign across the factors and report negative results.
6. Implement the Traitors environment without waiting for the full HiddenBench campaign.
7. After the HiddenBench pilot, run the ten-player Traitors pilot, then scale within the fixed budget if feasible.
8. Present the controlled HiddenBench results first, then the Traitors stress test or the reason a campaign stopped.

## Backward Compatibility

This CIP adds experiment code and does not change the public library.
Library changes belong to CIP-0016.
Existing CIP-0015 outputs stay the record of the scripted information-theoretic study.

## Testing Strategy

The calibration run must reproduce the scripted question answers once ids and clocks are set aside.
The judge is tested on the calibration run, where the true answers are known, before it is trusted on model-backed runs.
The withholding test is checked on the scripted policies, where withholding a fact has a known effect.
Language-model fact labels are scored against a human check, and the score is stored with the campaign.
A small number of HiddenBench tasks are also run in that benchmark's own harness, with the same model, as a behaviour check that our environment has not changed the game.

## Related Requirements

- REQ-0017, link questions about group behaviour on one run read three ways.
- REQ-0016, the store is the only medium.
- REQ-0015, the information-theoretic study this evaluation follows.
- REQ-0006, explanations of decisions.
- REQ-0007, traceable decision chains.
- REQ-0009, accountability for outcomes.

## Backlog Tasks

- [Calibrate the new links on scripted Hidden Profile](../backlog/features/2026-11-15_hidden-profile-store-calibration.md)
- [Add the model caller, the trace export, and the judge](../backlog/features/2026-11-15_trace-export-and-judge.md)
- [Run the HiddenBench pilot and campaign](../backlog/features/2026-11-15_hiddenbench-campaign.md)
- [Build Traitors on the store and run its pilot and campaign](../backlog/features/2026-11-15_traitors-campaign.md)

The library tasks that these depend on are listed in CIP-0016.

## Implementation Status

- [x] CIP-0016 contract available
- [x] Scripted Hidden Profile rerun through the store
- [x] Model caller, trace export, and judge
- [x] Three HiddenBench cases, focal questions and dataset revision selected
- [ ] Identical-records test on the scripted game
- [ ] HiddenBench pilot and gate
- [ ] HiddenBench campaign
- [ ] Traitors environment
- [ ] Traitors pilot and campaign
- [ ] Results written into the paper

## References

- CIP-0016, the library contract this study requires.
- CIP-0015, the scripted Hidden Profile study and its link-question result.
- CIP-0014, the Werewolf information-flow study, kept as background.
- CIP-0011, model-backed agents.
- [HiddenBench, ICML 2026](https://proceedings.mlr.press/v306/li26ej.html): full-information and forced-disclosure comparisons.
- [Hidden Profile Decision Making in Multi-Agent LLM Groups, CSCW Companion 2026](https://doi.org/10.1145/3785651.3831525): sharing and integration can separate in a hiring task.
- [The Traitors](https://arxiv.org/abs/2505.12923): published hidden-role setup and outcome measures.
- [TraceElephant, ACL 2026](https://aclanthology.org/2026.acl-long.912/): retain full inputs for a fair trace comparison.
- [AgentTrace](https://arxiv.org/abs/2603.14688): software can reconstruct links from execution logs.
- [Controlled Tests of Linguistic Effects in LLM Social-Deduction Agents](https://arxiv.org/abs/2611.09768): compare modified replays with unchanged, resampled controls.
- [When Agent Records Cannot Identify an Origin](https://arxiv.org/abs/2612.35142): the formal account of non-identifiable origins.
- Auditable Agents, arXiv 2604.05485.
- TriEx, arXiv 2604.20043.
- `experiments/information_flow/hidden_profile/`, the calibration game.
- `backlog/features/2026-10-07_causal-intervention-extension.md`, an earlier proposal for replay, scoped to environment transitions rather than to one decision.

## Progress Updates

### 2026-11-15

CIP drafted.
The baseline is one run read three ways.
HiddenBench is the first scenario and Traitors is the second.
Status is Proposed.
No experiment code is authorised by this document alone.

### 2026-11-15

Status moved to Accepted.
Backlog tasks are not created yet.
CIP-0016 remains the precondition for the library contract.

### 2026-11-15

Four backlog tasks were added.
All four wait on the CIP-0016 tasks.
No task is in progress.

### 2026-11-16

The scripted Hidden Profile game reads the store.
All 18 deals were rerun at logging levels 0, 1, and 2.
Level 1 and level 2 store the shown-record links.
Level 0 stores none.
Withholding the observation record stops the scripted disclosure.
The information-theoretic scores were not recomputed.

### 2026-11-16

A model call writes its prompt and its output while the call happens.
The export refuses record ids.
A rate limit or a context limit is stored on that same call, and the call still stops.
The judge is asked the same questions about the trace text and about the session records.
On the scripted Hidden Profile run, a judge that matches the exact answers has no errors, and a judge that does not is reported.

### 2026-12-05

Selected the three cases for the first paper evaluation and the checks for comparing auditors fairly.
Revised the scale decision and Traitors measure so that a tie or an inconclusive replay is reportable.
No model-backed pilot or campaign has run as part of this update.

### 2026-12-06

Live capture on the VM has started and no directory yet contains nine complete games.
Partial directories are kept and are not pilot outcomes.
The next capture uses a 180-second timeout and a 288-attempt cap.
That cap is the 144 turns plus one retry each.
The written ceiling remains 802.
Measurement stays blocked until the capture is complete and the 72 discussion turns are reviewed.

### 2026-12-07

A nine-game capture completed, but the proxy replayed stored replies for identical prompts.
The replay amendment above withdraws all six captures as outcomes and raises the ceiling to 1,667 attempts.
The live client now requests fresh replies and stops on a cached reply.

### 2026-12-23

The paper keeps four studies: the scripted game, HiddenBench, Traitors and the scale benchmark.
The claim is stated for all four and positioned against Geradts.
The identical-records test is added to the scripted game.
Entropy is limited to the scripted game.
The frozen HiddenBench pilot protocol is unchanged.

### 2026-12-28

The seven questions of CIP-001A are grouped by accountability, traceability, and explainability.
Results stay per question, and they are grouped by dimension.

### 2026-12-29

HiddenBench and Traitors now ask the fifteen core questions of CIP-001A.
The questions are grouped by dimension and by record or link.
Fact labels in free text come from a language model, checked by a person.
Scenario extras stay only for the withholding replay, Traitors roles and private channels, and the HiddenBench wrong-vote diagnosis.
