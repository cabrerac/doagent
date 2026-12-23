---
id: "2026-12-23_paper-manuscript-rewrite"
title: "Rewrite the DOAgent paper manuscript"
status: "Ready"
priority: "High"
created: "2026-12-23"
last_updated: "2026-12-23"
category: "documentation"
related_cips:
- "0017"
- "0018"
owner: "Christian Cabrera"
dependencies:
- "2026-12-23_related-work-and-bib-update"
- "2026-11-15_hiddenbench-campaign"
- "2026-11-15_traitors-campaign"
- "2026-12-23_synthetic-scale-benchmark"
tags:
- backlog
- documentation
- paper
---

# Task: Rewrite the DOAgent paper manuscript

## Description

Archive the October proposal text in `doagent-paper/` and rewrite the manuscript for the target venue.
Centre the paper on one claim: what an architecture records while agents run decides which questions about that run can be answered later, and at what cost.
Test that claim in four studies: the scripted Hidden Profile game, LLM HiddenBench, LLM Traitors, and the synthetic scale benchmark.

## Acceptance Criteria

- [ ] The October proposal text is archived and kept for reference.
- [ ] The target venue is chosen.
- [ ] The manuscript states the claim and says what it adds to Geradts (arXiv 2612.35142), who already formalises non-identifiable origins.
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

The framing, related work, library description and evaluation method can be drafted before the results exist.
A check rerun on 2026-12-23 reproduced the scripted information-theoretic scores exactly, but the byte costs of the session views changed.

## Related

- CIP: [0017](../../cip/cip0017_link-questions-two-scenarios.md)
- CIP: [0018](../../cip/cip0018_scalable-store-and-benchmarks.md)
- Depends on: [2026-12-23_related-work-and-bib-update](2026-12-23_related-work-and-bib-update.md)

## Progress Updates

### 2026-12-23

Task created as part of the plan to finalise the paper.
Not started.
