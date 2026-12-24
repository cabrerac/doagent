---
id: "2026-12-23_paper-manuscript-rewrite"
title: "Rewrite the DOAgent paper manuscript"
status: "Ready"
priority: "High"
created: "2026-12-23"
last_updated: "2026-12-24"
category: "documentation"
related_cips:
- "0017"
- "0018"
- "0019"
- "001A"
owner: "Christian Cabrera"
dependencies:
- "2026-12-23_related-work-and-bib-update"
- "2026-11-15_hiddenbench-campaign"
- "2026-11-15_traitors-campaign"
- "2026-12-23_synthetic-scale-benchmark"
- "2026-12-23_agents-in-several-processes"
tags:
- backlog
- documentation
- paper
---

# Task: Rewrite the DOAgent paper manuscript

## Description

Replace the October proposal text in `doagent-paper/` and write the manuscript for the target venue.
Christian writes the text.
The LaTeX files hold the section structure, writing notes as comments, and earlier text that can be reused.
Centre the paper on one claim: what an architecture records while agents run decides which questions about that run can be answered later, and at what cost.
Present it from the architecture side as well: data-orientation, complemented by decentralisation and openness, gives the design decisions, and the studies measure what each one gives.
Test that claim in four studies: the scripted Hidden Profile game, LLM HiddenBench, LLM Traitors, and the synthetic scale benchmark.

## Acceptance Criteria

- [x] The October proposal text is kept for reference, in commit 3cc8c94 of the paper repository.
- [x] Each section file has its structure, writing notes, and the earlier text that still applies.
- [x] The target venue is chosen: JAAMAS, with TOSEM as the backup.
- [ ] The deadline of the JAAMAS collection on engineering multi-agent systems is confirmed with its guest editors.
- [ ] The paper is moved from the AAMAS 2027 template to the JAAMAS template.
- [ ] The JAAMAS information sheet is written: main claim, evidence, closest related papers, and earlier publications.
- [ ] After the HiddenBench campaign, a decision is made on Nature Machine Intelligence.
- [ ] The manuscript states the claim and says what it adds to Geradts (arXiv 2612.35142), who already formalises non-identifiable origins.
- [ ] The introduction follows the six steps below: problem, cause, current answer, why that is not enough, our answer, evidence.
- [ ] The paper does not say that services cannot be audited.
- [ ] Data-orientation is called a new style for multi-agent systems, not a newly invented style.
- [ ] The claim that a new style is needed is no stronger than the comparison with service-style systems supports.
- [ ] All writing notes are removed before submission.
- [ ] Data as a first-class citizen is presented as the central principle, with decentralisation and openness as the two that complement it.
- [ ] Each principle is linked to a design decision and to a test, as in the table below.
- [ ] The paper says which part of decentralisation is logical, which is physical, and which was tested.
- [ ] Each baseline is described as our implementation and cites the paper that inspired it.
- [ ] Ties with a baseline are reported as ties.
- [ ] Conditional entropy of the cause given the recorded view is defined and reported for the scripted game only.
- [ ] The evaluation section covers all four studies, and each one answers its question below.
- [ ] The final results are written after all four studies are complete.
- [ ] The scripted study numbers come from a rerun on the current code, because the session sizes changed after CIP-0016.
- [ ] The related work and positioning subsection are included.
- [ ] The manuscript builds without errors.

## Implementation Notes

`doagent-paper/` was last changed in October and still holds the proposal text.
The four studies answer four questions:

1. Scripted game: can two runs with different origins leave identical records, and which extra record separates them?
2. HiddenBench: do recorded links help when real models paraphrase and make mistakes?
3. Traitors: does that hold with private channels and deception?
4. Scale: is it still affordable at 1,000 agents and 100,000 records?

### The argument of the introduction

1. Problem: agents work in groups, and we often cannot tell what each one knew, what it shared, or why the group decided as it did.
2. Cause: most of these systems are built as services, and services hide the data that explains the group.
3. Current answer: extend services to agents, as Agentic Services Computing and Agentic Service-Oriented Computing propose.
4. Why that is not enough: the service stays the main unit, so the data that explains the group is added beside the way agents cooperate.
5. Our answer: make shared data the way agents cooperate, complemented by decentralisation and openness.
6. Evidence: DOAgent and the four studies.

Both services papers ask for traces, provenance and audit records.
The argument is therefore about what must be added and what comes by design.
If extended services do equally well in the comparison of styles, the claim becomes a simpler alternative instead of a required style.

### Principles, decisions and tests

| Principle | Design decision | Test |
|---|---|---|
| Data as a first-class citizen | Agents communicate only through the store, which records what each decision was shown | Which questions each way of recording can answer |
| Decentralisation | The same agents run as centralised, federated or peer-to-peer, with one store or with separate stores | The same questions when agents see part of the data, and when the data is split |
| Openness | Agents join and leave during a run, and the rules in force are stored | The same questions while membership changes |

Physical decentralisation is claimed only after the runs with one store per process exist.
Until then the paper says that decentralisation is logical.
The baselines and the two added situations are designed in CIP-001A.

The framing, related work, library description and evaluation method can be drafted before the results exist.
A check rerun on 2026-12-23 reproduced the scripted information-theoretic scores exactly, but the byte costs of the session views changed.

## Related

- CIP: [0017](../../cip/cip0017_link-questions-two-scenarios.md)
- CIP: [0018](../../cip/cip0018_scalable-store-and-benchmarks.md)
- CIP: [0019](../../cip/cip0019_local-views-and-shared-log.md)
- CIP: [001A](../../cip/cip001A_baselines-from-related-work.md)
- Depends on: [2026-12-23_related-work-and-bib-update](2026-12-23_related-work-and-bib-update.md)

## Progress Updates

### 2026-12-23

Task created as part of the plan to finalise the paper.
Not started.

### 2026-12-24

The three principles, their design decisions and their tests were added.
The comparison with baselines from related work was added.

The order of the introduction was corrected: it starts from the problem and not from data-orientation.
The section files of the paper now hold structure, notes and reused text.
No new paper text was drafted.

JAAMAS was chosen as the target journal.
The reasons and the other venues are in the venues file of the diary.
