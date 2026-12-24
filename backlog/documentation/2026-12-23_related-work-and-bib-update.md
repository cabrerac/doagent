---
id: "2026-12-23_related-work-and-bib-update"
title: "Update related work and the paper bibliography"
status: "Ready"
priority: "High"
created: "2026-12-23"
last_updated: "2026-12-24"
category: "documentation"
related_cips:
- "0017"
- "0018"
- "001A"
owner: "Christian Cabrera"
dependencies: []
tags:
- backlog
- documentation
- paper
- related-work
---

# Task: Update related work and the paper bibliography

## Description

Bring the related work and `doagent-paper/references.bib` up to date for the paper.
Read and position the paper against Geradts, "When Agent Records Cannot Identify an Origin" (arXiv 2612.35142).
Add the citations already listed in CIP-0017, the shared-data and event-sourcing lineage, provenance and observability tools, and the 2026 multi-agent incidents.
Write an explicit differentiation from dataflow, Kahn process networks, Spark, databases, blackboards, and tuple spaces.

## Acceptance Criteria

- [ ] Geradts (arXiv 2612.35142) is read, and the paper states how its architectural claim differs.
- [ ] Exhibit (arXiv 2612.02531) and Zhao et al., "Auditable claims about AI agents" (arXiv 2610.07459), are read and positioned, because both ask when agent records can support a claim.
- [ ] The CIP-0017 references are in `references.bib`: HiddenBench, Traitors, TraceElephant, AgentTrace, Auditable Agents, and TriEx.
- [ ] The bibliography covers Linda tuple spaces, LLM blackboard systems, event-sourced agent architectures, PROV-AGENT, OpenTelemetry GenAI agent spans, and LangGraph checkpointing.
- [ ] The shared-log and local-state lineage is cited: Tango and Kafka Streams.
- [ ] ActiveGraph, ESAA, ScaleMAS and LbMAS are read, and the paper states how DOAgent differs from each.
- [ ] Proof of Context, Plasmod, LogAct, Collaborative Memory and DeALOG are read, and the paper states how DOAgent differs from each.
- [ ] GProM is cited for rebuilding past reads from a log, and database provenance work is searched before any novelty claim is written.
- [ ] AgentFootprint and Agent Flight Recorder are cited for storage cost and for comparing ways of recording.
- [ ] Who&When is cited for the outputs-only baseline.
- [ ] Every baseline in CIP-001A cites the paper that inspired it.
- [ ] The related work separates papers that start from a problem from papers that start from shared data, as described below.
- [ ] Agentic Services Computing and Agentic Service-Oriented Computing are read in full and discussed as the main alternative.
- [ ] ScaleMAS is discussed as the closest paper on design, with what it does and does not cover.
- [ ] The paper uses the contribution statement below, or a later agreed version.
- [ ] The paper does not claim that a shared log with derived views is new.
- [ ] The 2026 multi-agent incidents used as motivation are cited, with the scope of DOAgent stated honestly.
- [ ] A positioning subsection answers the earlier reviewer criticism by separating the data-oriented style from dataflow, Kahn process networks, Spark, databases, blackboards, and tuple spaces.
- [ ] Every bibliography entry is cited in the text, and every citation has an entry.

## Implementation Notes

`references.bib` still holds the entries from the October proposal.
Geradts was posted on 2026-12-21, is theoretical, and names an empirical demonstration as its most important next step.
Present our scripted study as that demonstration, not as the formal result.
Keep claims about incidents limited to what the sources report.
DOAgent records and exposes coordination lineage after the fact. It is not runtime containment.

### Contribution statement

When agents work in groups, it is hard to tell what each one knew, what it shared, and why the group decided as it did.
One cause is that these systems are built as services, which hide the data that explains the group.
Recent proposals extend services to agents, and add traces and provenance beside the way agents cooperate.
We propose data-oriented architecture as a new style for multi-agent systems, with data as a first-class citizen, complemented by decentralisation and openness.
We turn each principle into explicit design decisions about how agents cooperate.
Agents communicate only through shared data with reading rules, so the library can record what each decision was shown.
We then measure which questions about information flow between agents can be answered later, compared with other ways of recording.
We also measure the cost as teams grow, as the data is split across stores, and as agents join and leave.

The parts about split data and changing membership stay in the statement only if those runs are done.

Do not write "first".
Write "a new style for multi-agent systems", because the survey already published the style itself.
Do not write that services cannot be audited.
Do not claim that a record was used because it was shown.

### Where the other papers start

| Start | Papers | Position |
|---|---|---|
| A problem | Proof of Context, Exhibit, Agent Flight Recorder | They start from poisoned memory, security incidents and disputes. They add a recorder and do not say how agents should cooperate. |
| Services | Agentic Services Computing, Agentic Service-Oriented Computing | They extend an existing style to agents. They ask for traces, provenance and audit records, and the service stays the main unit. |
| Shared data | ActiveGraph, LogAct, DeALOG, ScaleMAS | A shared log or store is their main design choice. |

We cannot say that we are the first to start from shared data.
We can say that we start from a published style, make each design decision explicit, and test what each one gives.

The services papers are the main alternative, because the introduction argues against extending services.
A search of both texts found no mention of the data dichotomy or of data-oriented architecture.
They have been read in part only.

ScaleMAS is the closest on design.
It contrasts agent-centric design with substrate-centric design, and agents can leave and return.
It aims at better task results at scale, and every agent can read every message.
Its text does not mention decentralisation.
It has been read in part only, so read it fully before writing this comparison.

### Papers found in the search of 2026-12-24

Closest to recording what an agent was shown:

- Proof of Context: https://atmem.ai/research/proof-of-context.pdf
- Exhibit: https://arxiv.org/abs/2612.02531
- TraceElephant: https://arxiv.org/abs/2604.22708
- AgentFootprint: https://arxiv.org/abs/2607.11149
- Agent Flight Recorder: https://arxiv.org/abs/2609.01931
- DEMM-Bench: https://arxiv.org/abs/2606.20634
- Who&When: https://arxiv.org/abs/2505.00212

Closest to a shared store or log with visibility rules:

- LogAct: https://arxiv.org/abs/2604.07988
- Plasmod: https://arxiv.org/abs/2612.07772
- Collaborative Memory: https://arxiv.org/abs/2505.18279
- DeALOG: https://arxiv.org/abs/2602.00996
- ESAA-Conversational: https://arxiv.org/abs/2606.23752

Extending services to agents:

- Agentic Services Computing: https://arxiv.org/abs/2509.24380
- Agentic Service-Oriented Computing, a manifesto: https://arxiv.org/abs/2607.12619
- Moving from monolithic to microservices architecture for multi-agent systems: https://arxiv.org/abs/2505.07838
- Towards a trustworthy and governable Internet of Agentics: https://arxiv.org/abs/2611.03066

Rebuilding past reads from a log:

- GProM, TaPP 2014: https://www.cs.uic.edu/~bglavic/dbgroup/assets/pdfpubls/AG14.pdf
- Reenactment, the longer journal paper: https://www.cs.uic.edu/~bglavic/dbgroup/assets/pdfpubls/AG17c.pdf

Testing whether shown information mattered, and social games:

- Causal Agent Replay: https://arxiv.org/abs/2606.08275
- Werewolf belief audit: https://arxiv.org/abs/2607.10814
- MafiaScope: https://arxiv.org/abs/2607.10645

Papers found while designing the local views:

- Tango, SOSP 2013: https://sigops.org/s/conferences/sosp/2013/papers/p325-balakrishnan.pdf
- Kafka Streams architecture: https://kafka.apache.org/42/streams/architecture/
- LangGraph DeltaChannel: https://github.com/langchain-ai/langgraph/pull/7586
- ActiveGraph: https://arxiv.org/abs/2605.21997
- ESAA: https://arxiv.org/abs/2602.23193
- ScaleMAS: https://arxiv.org/abs/2610.16120
- LbMAS, LLM blackboards: https://arxiv.org/abs/2507.01701
- AI Metropolis: https://arxiv.org/html/2411.03519
- AutoGen distributed runtime: https://microsoft.github.io/autogen/stable/user-guide/core-user-guide/framework/distributed-agent-runtime.html
- PROV-AGENT: https://arxiv.org/html/2508.02866

## Related

- CIP: [0017](../../cip/cip0017_link-questions-two-scenarios.md)
- CIP: [0018](../../cip/cip0018_scalable-store-and-benchmarks.md)
- CIP: [001A](../../cip/cip001A_baselines-from-related-work.md)
- Paper: `doagent-paper/references.bib`

## Progress Updates

### 2026-12-23

Task created as part of the plan to finalise the paper.
Not started.

### 2026-12-24

First search of related work done.
The papers found and the proposed contribution statement were added.

The papers were grouped by where they start, and ScaleMAS was named as the closest on design.

The contribution statement now starts from the problem, as the introduction does.
The papers that extend services to agents were added as the main alternative.
