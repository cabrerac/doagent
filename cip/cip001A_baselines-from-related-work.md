---
author: "Christian Cabrera"
created: "2026-12-24"
id: "001A"
last_updated: "2026-12-29"
status: "In Progress"
compressed: false
related_requirements:
- "0017"
- "0018"
- "0003"
- "0004"
related_cips:
- "0015"
- "0017"
- "0018"
- "0019"
tags:
- cip
- evaluation
- baselines
- decentralisation
- openness
title: "Baselines and Situations from Related Work"
---

# CIP-001A: Baselines and Situations from Related Work

## Status

- [x] Proposed - Initial idea documented
- [x] Accepted - Approved, ready to start work
- [x] In Progress - Actively being implemented
- [ ] Implemented - Work complete, awaiting verification
- [ ] Closed - Verified and complete
- [ ] Rejected - Will not be implemented
- [ ] Deferred - Postponed

## Summary

The paper makes two comparisons.
The first is between styles: services as they are, services extended for agents, and DOAgent.
The second is between ways of recording what agents did.
We implement each recording approach ourselves and cite the paper that inspired it.
All recording approaches use the same run, so only the evidence differs.
Each one is labelled by the style it belongs to, so records of both styles are compared in every game.
Real service systems run on the scripted game only.
Two situations are added: a true fact that is removed, and agents that join and leave.

**Which requirements does this CIP address?** REQ-0017 and REQ-0018, with REQ-0003 and REQ-0004 for the tests of decentralisation and openness.

## Motivation

Several 2026 papers record what agents saw or did, and few compare their approach with the others.
Without such a comparison, a reader cannot tell what the data-oriented design adds.

The paper has two sides.
One is the evaluation, which goes from exact answers in a scripted game to cost at scale.
The other is the architecture, which links how agents cooperate to a published style with explicit design decisions.
The introduction argues that extending services is not enough and that multi-agent systems need a new style.
Baselines that all record a DOAgent run cannot support that argument alone, because the agents cooperate through the store in all of them.
The comparison with real service systems is there for that reason.

The recording baselines serve the first side.
The comparison of styles serves the second.
The two situations connect both sides, because they test the principles and not only the records.

## Detailed Description

### Principles, decisions and tests

Data-oriented architecture has three principles.
Data as a first-class citizen is the central one, and decentralisation and openness complement it.

| Principle | Design decision | Test |
|---|---|---|
| Data as a first-class citizen | Agents communicate only through the store, which records what each decision was shown | Which questions can be answered from each baseline |
| Decentralisation | The same agents run as centralised, federated or peer-to-peer, first by reading rules and then with separate stores | The same questions when agents see part of the data, and when the data is split |
| Openness | Agents join and leave during a run, and the rules in force are stored | The same questions while membership changes |

### Comparison of styles

| Version | What it is | What it shows |
|---|---|---|
| Services as they are | The scripted game on MARBLE, with one log per component | What the current style gives |
| Extended services | The same system, with traces, provenance and audit records added | What extending the style gives, and what had to be added |
| DOAgent | The same game through the shared store | What the new style gives by design |

The first and third versions exist from CIP-0015 and follow the same scripted steps.
In that study, logging level 1 and the complete service logs tied on 162 answers.
DOAgent answered another 162 that the logs did not state.
The service logs were much smaller.
These numbers are older than CIP-0016 and must be rerun.

The extended version starts from the structured service trace of CIP-0015.
Its fields are chosen from what Agentic Services Computing and Agentic Service-Oriented Computing ask for, and not from the DOAgent record.
A service may log anything it sent, received, returned or enforced.
That includes the chances an agent reports for each option, and the access rules with the time they changed.
In CIP-0015 the service logs left out the reported chances.
Of the 162 wins, 144 asked about those chances.
The other 18 asked which votes produced the group decision.
Those wins say little about the style, because a service could log the chances and the votes.
With complete records, ties are expected on this game.
Differences are more likely when logs are missing, when agents come and go, or when models paraphrase.

The versions are compared on:

- The questions below.
- What had to be added to the services: components, fields and calls.
- Storage and recording time.
- The answers left when some logs or stores are missing.
- The answers left when agents join and leave.

If MARBLE does not support agents that join and leave, that is reported and no result is invented for it.

The extended version may tie with DOAgent, because it can store the same information.
The claim is then about what must be added and what comes by design.
If it also does equally well with missing data and changing membership, the paper says a simpler alternative and not a required style.

Real service systems run on the scripted game only, and the paper states that limit.
In a model-backed game, two live systems would hold different conversations, so a difference could come from chance.
The other games compare service-style records instead, as described below.
On the scripted game, the service-style records are checked against the logs of the real service systems.
If both give the same answers there, that supports using the service-style records in the other games.
If they differ, the difference is reported and the claim for the other games is reduced.
Feeding the saved HiddenBench replies through real services is a possible later step, and it is not part of this plan.

### Recording baselines

| Baseline | What it stores | Style label | Inspired by |
|---|---|---|---|
| Outputs only | What each agent said and did, without its inputs | Services as they are | Who&When, and the output-only setting of TraceElephant |
| Full trace | The complete prompt and output of every call | Extended services | TraceElephant |
| Typed events, actions only | One structured event per action, in a hash chain | Extended services | Agent Flight Recorder, and the OpenTelemetry baseline of Exhibit |
| Typed events, with sources | The same events, plus the id and content hash of every source used | Extended services, the strongest version | The context provenance field of Agent Flight Recorder |
| Signed receipts | The exact ordered list served, signed and chained | Extended services, with a component that checks every read | Proof of Context |
| Log position | The reader and how far the log had been read | Shared log, not service-style | GProM and Tango |

The style labels are ours, and the cited papers do not use them.
A baseline built from a DOAgent run is called a service-style record, and never a service-based system.
Service-style records are split per agent, because each service keeps its own log.
Answering a question about several agents then means joining several logs, and that cost is counted.

The paper calls each one an implementation inspired by the cited work.
It never presents one as a rerun of the authors' system.

Typed events have two versions so that the comparison is fair.
Agent Flight Recorder stores the retrieval sources an action consumed.
A version without them alone would be weaker than the published design.

The log-position baseline rebuilds the shown list from the log and the visibility records.
No paper found so far does this for agents with reading rules, so the paper says that we adapt it.

The receipts baseline needs a component that every read passes through.
With one store, the session plays that role.
With several stores, each process needs its own.
The witness and the public log of Proof of Context protect against tampering, which is outside our claim, so they are not implemented.

### Questions

Every baseline is asked the same core questions.
The questions are chosen because they matter for interpretability and for the unpaid work of reconstructing what happened.
They are not chosen to make DOAgent look better.
They cover answers that one log can give, and answers that need links between records.
The scripted game, HiddenBench, and Traitors all ask this core set.

Accountability asks who acted, who sent or received information, and who produced an outcome.
Traceability asks for the chain of events that matter, including the chain that produced an outcome.
Explainability asks for the reason behind a named decision, and whether the decision matches that reason.

A record question is answered from the record in front of you.
A link question starts at one record and follows a link to earlier records.
If the link is missing, the answer is not stated.

| Dimension | Record questions | Link questions |
|---|---|---|
| Accountability | 1, 2 and 3 | 4 |
| Traceability | 5 and 6 | 7, 8, 9, 10 and 11 |
| Explainability | 12 | 13, 14 and 15 |

1. Who sent this named information?
2. Who received this named information?
3. What did this agent do at this step, and which options did they have?
4. Which agents produced the group decision, and what did each one vote?
5. In what order did these named events happen?
6. Which message first delivered this named information to this named agent?
7. What was this agent looking at when they made this named decision?
8. Which agents had been shown this named information before they made this named decision?
9. Which earlier records does this named decision point at?
10. What path did this named information take from its source to this named agent?
11. What chain of events produced this named outcome?
12. What reason did this agent report for this named decision?
13. Why did this agent make this named decision?
14. How did the reported reason change after this named information?
15. Did this named decision match the reason the agent reported?

Named information is a named fact in the scripted game.
In HiddenBench and Traitors it is a named message, unless the question needs a named fact in free text.
A named fact in free text uses the fact-label protocol below.

Question 3 takes a named agent and a named step as input.
In the scripted game the step is a disclosure step or a vote step.
The actions are send a named fact, or vote for a route.
The options are the facts the agent could still send, or the routes still open.
In HiddenBench the step is a discussion step or a vote step.
The actions are state a message, or vote for a site or candidate.
The options are the allowed messages, or the sites or candidates on the ballot.
In Traitors the step is a message step or a banish vote.
The actions are send a message, or vote for a player.
The options are the allowed messages, or the players who can still be banished.
If the records show the action but not the option set, the first part can be answered and the second part is missing evidence.

Question 11 takes a named outcome as input.
In the scripted game that outcome is the group choice of a named route.
In HiddenBench it is the group choice of a named site or candidate.
In Traitors it is a named banishment, or a named night action.

Question 12 takes a named agent and a named decision as input.
In the scripted game the reason is the chances reported for each route.
In HiddenBench and Traitors the reason is the stated reason recorded for that decision.
Question 14 needs the reason reported before the named information and the reason reported after it.
The answer is those two reports, and whether they changed.
No person writes a summary of a long game to answer that question.

The reading-permission question is not a core question.
Reading does not imply action.
The influence question is not a core question.
Influence is a harder claim than who voted or who sent.
Who held this named information is left out of the core list.
Holding can support an explanation, but the question asks who possessed the information.

Scenario extras stay only where a study has a fact the core list does not cover.
HiddenBench and Traitors keep the withholding replay.
Traitors keeps role and private-channel checks.
HiddenBench keeps the wrong-vote diagnosis that uses the core answers.
An extra that only restates a core question is dropped.

Answers name agents, rounds, facts and messages, and never record identifiers.
That way no baseline is at an advantage from the names DOAgent happens to use.
Each answer takes one form:

| Question | Answer form |
|---|---|
| 1 | The agent who sent the information, or that nobody sent it |
| 2 | The set of agents who received the information, possibly empty |
| 3 | The action, and the set of options the agent had |
| 4 | The set of agents, and the vote of each one |
| 5 | The named events in time order |
| 6 | The message that first delivered the information, or that none did |
| 7 | The set of records or facts the agent was looking at |
| 8 | The set of agents shown the information before the decision |
| 9 | The set of earlier records the decision points at |
| 10 | The ordered steps that carried the information, or an empty path if it never arrived |
| 11 | The ordered events that produced the outcome |
| 12 | The reason the agent reported |
| 13 | The reported reason, and the information the decision used |
| 14 | The reason before, the reason after, and whether they changed |
| 15 | Whether the decision matched the reported reason |

An answer is scored as correct, wrong, or no answer because the evidence is missing.
Exhibit inspired the third outcome.
A baseline that says the evidence is missing is not counted as wrong.
Only an exact answer counts as correct.
A partly correct set is wrong, and its score also reports the shared share of the two sets.
A path or a chain reports the share of its steps shared from the start.
An empty set, an empty path, or an empty chain is a real answer, and it differs from missing evidence.
Results are shown per question, grouped by dimension and by record or link.
A dimension summary may be added.
The results are never collapsed into one total.

The questions of CIP-0015 map onto these as follows.
Who sent, who received, who acted, and which votes produced the group choice map to questions 1 to 4.
The order, the first delivery, what the player was looking at, the earlier records, and the path map to questions 5, 6, 7, 9 and 10.
Which agents had been shown the information maps to question 8.
Which update produced the result maps to question 11.
The reported chances, the reason for the vote, the chance change, and whether the vote matched the chances map to questions 12 to 15, with the reason named for each study.
Who could see a fact is dropped, because reading does not imply action.
Who held a fact is left out of the core list.

### Fact labels in free text

A free-text message does not carry the id of the fact it states.
A language model labels each discussion turn.
The label says which named facts the turn states, and whether removing the whole turn also removes other evidence.
A person checks those labels.
The current 72-turn HiddenBench pilot can still be checked in full.
Longer games use a human-checked sample.
The paper reports how often the model labels matched the human check.
Auditors do not receive the human labels.
The scripted game does not need this protocol, because facts have ids.

### Situation 1: a true fact is removed

One true fact is removed.
The questions are who had been shown it, who passed it on, and whose vote changes without it.
The ways of tracing the effect come from Proof of Context, which tests them on planted content.

In the scripted game the same deal is run with and without the fact.
The two runs give the exact set of changed votes.
Four ways of finding that set are compared:

- Flag every later decision.
- Follow the recorded links from the fact.
- Replay every decision without the fact.
- Replay only the decisions that the links reach.

Each one is scored by precision, recall and the number of decisions replayed.
Proof of Context reports that following links alone already matched replay in its scaling runs.
The same may happen here, and it is reported if it does.

In model-backed games, two runs differ by chance as well as by the removed fact.
There, exposure is scored against the game's own reference, and the effect on a vote is estimated with paired repeats of one decision.
The withholding test of CIP-0017 already does this for HiddenBench.

No false fact is planted.
In HiddenBench it would need extra games and could change the correct answer.
In Traitors, the traitors can make false claims on their own, and the effect of their messages is estimated in the same way.
The paper therefore does not claim an exact measurement of how false information spreads.

### Situation 2: agents that join and leave

Agents join and leave during the run, and the peer map changes with them.
The idea comes from the unreliable-membership test in ScaleMAS.
ScaleMAS measures task results.
Here the measure is whether the questions still have correct answers.

Two choices are tested both ways:

- A newcomer can read the earlier records, or only the records written after it joined.
- An agent that leaves keeps its log available, or takes its log with it.

The second choice matters most for records split per agent.
With one shared store, the records of an agent that left stay in the store.
With one store per process, the same loss can happen to DOAgent, and it is tested there too.

The log-position baseline depends on the rules in force at each read, so this situation tests it directly.
This situation runs without models, and the paper states that limit.

### A larger scripted game

The scripted game has three agents in a fixed ring, which is too few for joining and leaving.
A larger version is added, and the three-agent version stays as the reference.
The number of agents, facts and rounds already comes from a configuration.
Joining and leaving needs a change to the rules, because the ring is fixed.
The larger game keeps exact answers, because the rules still decide every vote.
If its deals are too many to list, a fixed sample is used and its uncertainty is reported.

### Where each part runs

| Study | Recording baselines | Real service systems | Situations |
|---|---|---|---|
| Scripted Hidden Profile | All six, with exact answers | Yes, as they are and extended | Both |
| HiddenBench campaign | All six, from the records and traces of each game | No | Removed fact |
| Traitors | All six, with private channels | No | Removed messages, including those of traitors |
| Scale benchmark | All six, for storage and time | No | Joining and leaving |

The six recording baselines run in every study.
Only the real service systems are limited to the scripted game.

The HiddenBench pilot keeps its frozen protocol.
The baselines start with the campaign.
If they are also computed on pilot data, that result is labelled exploratory.

### Keeping the comparison fair

- Every recording baseline is built from the same run, with the same reading permissions.
- The three styles follow the same scripted steps.
- None of them sees the evaluator's key.
- Code answers a question whenever the evidence allows it.
- A judge model reads the full trace and the outputs, and the full trace is also read by code.
- Text matching is the same for every baseline that needs it.
- Each baseline is tuned on the scripted game only, and then used unchanged in the other studies.
- Service-style records may hold the reported chances and the access rules, as the extended services do.
- The questions and scoring rules are fixed before the results are seen.

### Expected ties

Receipts and typed events with sources store the same list as DOAgent.
They should tie with it on what an agent was shown.
Differences may appear in storage, in recording time, in questions that join several agents, and when the data is split across stores.
These are expectations, not results.
A tie is reported as a tie.

### Decentralised stores

CIP-0019 plans several processes that share one store, and then one store per process.
With separate stores there is no single log.
The log-position baseline then needs one position per store.
The receipts baseline needs a signing component in every process.
The questions are asked again on the joined stores, and the extra storage, messages and time are reported.

### What this does not do

It does not test protection against an attacker who changes the records.
It does not claim that a shown record was used.
It does not claim that the cited systems would score the same as our versions of them.

## Implementation Plan

1. Fix the questions and the scoring rules.
2. Build a larger scripted game with varied group sizes, some of them ending in a wrong group decision.
3. Build the baselines on the scripted games and check them against the exact answers.
4. Rerun the MARBLE version, build the extended version, compare the three versions, and check the service-style records against them.
5. Add the removed fact, then joining and leaving in the larger game.
6. Measure storage and time in the scale benchmark.
7. Run the baselines in the HiddenBench campaign and in Traitors.
8. Repeat the scripted game and the scale benchmark with one store per process, after that part of CIP-0019 exists.

## Backward Compatibility

The baselines are experiment code and stay out of the public library.
Saved runs and the frozen pilot do not change.

## Testing Strategy

- On the scripted game, each baseline gives the exact answer wherever its evidence allows one.
- A baseline returns no answer when its evidence is removed.
- The log-position baseline rebuilds the same shown lists as the stored ones, with fixed rules, changing rules and read limits.
- The run with the fact and the run without it differ only through that fact.
- The service-style records and the logs of the real service systems are compared question by question on the scripted game.
- The larger scripted game gives the same answers as the current one when it is configured with the same three agents.
- The extended service version gives the exact answer wherever its added records allow one.
- Building the baselines does not change what any agent is shown.

## Related Requirements

- REQ-0017: link questions about group behaviour.
- REQ-0018: scalable store.
- REQ-0003: decentralisation spectrum.
- REQ-0004: open participation.

## Implementation Status

- [x] Questions and scoring rules fixed
- [x] Larger scripted game
- [ ] Baselines on the scripted game
- [ ] Comparison of styles on the scripted game
- [ ] Service-style records checked against the real service systems
- [ ] Removed fact in the scripted game
- [ ] Joining and leaving in the larger scripted game
- [ ] Storage and time in the scale benchmark
- [ ] Baselines in the HiddenBench campaign
- [ ] Baselines in Traitors
- [ ] Runs with one store per process

## References

- [Machine Learning Systems: A Survey from a Data-Oriented Perspective](https://dl.acm.org/doi/10.1145/3769292): the three principles.
- [Agentic Services Computing](https://arxiv.org/abs/2509.24380): services extended to agents.
- [Agentic Service-Oriented Computing](https://arxiv.org/abs/2607.12619): six principles for agents as services, including observability.
- CIP-0015: the DOAgent and MARBLE versions of the scripted game.
- [Proof of Context](https://atmem.ai/research/proof-of-context.pdf): receipts, tracing methods and AgentOutbreak.
- [Exhibit](https://arxiv.org/abs/2612.02531): explicit gaps in the evidence and the OpenTelemetry baseline.
- [Agent Flight Recorder](https://arxiv.org/abs/2609.01931): structured events in a hash chain.
- [TraceElephant](https://arxiv.org/abs/2604.22708): full traces compared with outputs only.
- [Who&When](https://arxiv.org/abs/2505.00212): failure attribution from outputs.
- [GProM](https://www.cs.uic.edu/~bglavic/dbgroup/assets/pdfpubls/AG14.pdf): rebuilding past reads from an audit log.
- [Tango](https://sigops.org/s/conferences/sosp/2013/papers/p325-balakrishnan.pdf): rebuilding state from a shared log.
- [ScaleMAS](https://arxiv.org/abs/2610.16120): agents that leave and return during a run.

## Progress Updates

### 2026-12-24

CIP drafted after the search of related work.
The comparison of styles was added, because the recording baselines cannot test the argument for a new style.

After a first review, each recording baseline has a style label, and the group decision question was added.
The planted false fact was replaced by removing a true fact.
A larger scripted game was added for joining and leaving.
The plan now says that the recording baselines run in every study, and the real service systems on the scripted game only.
The new version was reviewed and accepted on the same day.
Four backlog tasks were created for steps 1 to 4 of the plan.
Steps 5 to 7 belong to the existing tasks for the scale benchmark, the two campaigns and the agents in several processes.
The questions and scoring rules were then fixed in code.
Of the 162 earlier wins, 144 depended on the reported chances that the service logs did not store.
The three-agent game was also found to be too uniform: every deal ends with the same correct unanimous vote.
A larger game with varied group sizes and some wrong decisions now comes before the baselines.
No code is authorised by this document alone.

### 2026-12-26

The larger scripted game is built for three, five, and ten agents.
The three-agent game stays the 18-deal reference.
Five agents are counted exactly.
Ten agents use the fixed sample of 1000 deals.

### 2026-12-28

The seven questions are grouped by accountability, traceability, and explainability.
Results stay per question, and they are grouped by dimension.
Question 7 is explainability, because it asks for the votes and for what each voter had been shown.

### 2026-12-29

The core questions are now fifteen, grouped by dimension and by record or link.
They are chosen for interpretability, not to favour DOAgent.
Fact labels in free text come from a language model, checked by a person.
Scenario extras stay only for the withholding replay, Traitors roles and private channels, and the HiddenBench wrong-vote diagnosis.
