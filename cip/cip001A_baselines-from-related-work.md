---
author: "Christian Cabrera"
created: "2026-12-24"
id: "001A"
last_updated: "2026-12-24"
status: "Proposed"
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
- [ ] Accepted - Approved, ready to start work
- [ ] In Progress - Actively being implemented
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
Two situations are added to the four studies: a planted false fact, and agents that join and leave.

**Which requirements does this CIP address?** REQ-0017 and REQ-0018, with REQ-0003 and REQ-0004 for the tests of decentralisation and openness.

## Motivation

Several 2026 papers record what agents saw or did, and few compare their approach with the others.
Without such a comparison, a reader cannot tell what the data-oriented design adds.

The paper has two sides.
One is the evaluation, which goes from exact answers in a scripted game to cost at scale.
The other is the architecture, which links how agents cooperate to a published style with explicit design decisions.
The introduction argues that extending services is not enough and that multi-agent systems need a new style.
Baselines that all record a DOAgent run cannot support that argument, because the style is the same in all of them.
The comparison of styles is there for that reason.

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
This comparison runs on the scripted game only, and the paper states that limit.

### Recording baselines

| Baseline | What it stores | Inspired by |
|---|---|---|
| Outputs only | What each agent said and did, without its inputs | Who&When, and the output-only setting of TraceElephant |
| Full trace | The complete prompt and output of every call | TraceElephant |
| Typed events, actions only | One structured event per action, in a hash chain | Agent Flight Recorder, and the OpenTelemetry baseline of Exhibit |
| Typed events, with sources | The same events, plus the id and content hash of every source used | The context provenance field of Agent Flight Recorder |
| Log position | The reader and how far the log had been read | GProM and Tango |
| Signed receipts | The exact ordered list served, signed and chained | Proof of Context |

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

Every baseline is asked the same questions:

1. What was this agent shown before this decision?
2. Which agents had been shown a named fact before they voted?
3. Which facts were held by an agent and never shared?
4. By what path did a fact reach an agent?
5. Which decisions changed because of a fact?
6. Who was allowed to read a record at that time?

Questions 2, 3 and 4 join several agents, and that is where a difference is expected.
Question 5 needs replays as well as records.

An answer is scored as correct, wrong, or no answer because the evidence is missing.
Exhibit inspired the third outcome.
A baseline that says the evidence is missing is not counted as wrong.

### Situation 1: a planted false fact

One fact is changed before the run starts.
The questions are who was shown it, who passed it on, and whose vote changed.
The idea comes from AgentOutbreak, the benchmark in Proof of Context.

In the scripted game the same deal is run with and without the false fact.
The two runs give the exact set of changed votes.
Four ways of finding that set are compared:

- Flag every later decision.
- Follow the recorded links from the false fact.
- Replay every decision without the false fact.
- Replay only the decisions that the links reach.

Each one is scored by precision, recall and the number of decisions replayed.
Proof of Context reports that following links alone already matched replay in its scaling runs.
The same may happen here, and it is reported if it does.

In model-backed games, two runs differ by chance as well as by the false fact.
There, who was shown the fact is scored exactly, and its effect on a vote is estimated with paired repeats.

### Situation 2: agents that join and leave

Agents join and leave during the run, and the peer map changes with them.
The idea comes from the unreliable-membership test in ScaleMAS.
ScaleMAS measures task results.
Here the measure is whether the questions still have correct answers.

The log-position baseline depends on the rules in force at each read, so this situation tests it directly.

### Where each part runs

| Study | Recording baselines | Situations |
|---|---|---|
| Scripted Hidden Profile | All, with exact answers, and the comparison of styles | Both |
| HiddenBench campaign | All, from the records and traces of each game | False fact |
| Traitors | All, with private channels | A traitor's false claim plays the role of the false fact |
| Scale benchmark | All, for storage and time | Joining and leaving |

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
- Each baseline is tuned on the scripted game only, before the model-backed runs.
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
2. Build the baselines on the scripted game and check them against the exact answers.
3. Rerun the MARBLE version, build the extended version, and compare the three styles.
4. Add the false fact, then joining and leaving, to the scripted game.
5. Measure storage and time in the scale benchmark.
6. Run the baselines in the HiddenBench campaign and in Traitors.
7. Repeat the scripted game and the scale benchmark with one store per process, after that part of CIP-0019 exists.

## Backward Compatibility

The baselines are experiment code and stay out of the public library.
Saved runs and the frozen pilot do not change.

## Testing Strategy

- On the scripted game, each baseline gives the exact answer wherever its evidence allows one.
- A baseline returns no answer when its evidence is removed.
- The log-position baseline rebuilds the same shown lists as the stored ones, with fixed rules, changing rules and read limits.
- The run with the false fact and the run without it differ only through that fact.
- The extended service version gives the exact answer wherever its added records allow one.
- Building the baselines does not change what any agent is shown.

## Related Requirements

- REQ-0017: link questions about group behaviour.
- REQ-0018: scalable store.
- REQ-0003: decentralisation spectrum.
- REQ-0004: open participation.

## Implementation Status

- [ ] Questions and scoring rules fixed
- [ ] Baselines on the scripted game
- [ ] Comparison of styles on the scripted game
- [ ] False fact in the scripted game
- [ ] Joining and leaving in the scripted game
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
No code is authorised by this document alone.
