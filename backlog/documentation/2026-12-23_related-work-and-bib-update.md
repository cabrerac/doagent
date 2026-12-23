---
id: "2026-12-23_related-work-and-bib-update"
title: "Update related work and the paper bibliography"
status: "Ready"
priority: "High"
created: "2026-12-23"
last_updated: "2026-12-23"
category: "documentation"
related_cips:
- "0017"
- "0018"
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
- [ ] The 2026 multi-agent incidents used as motivation are cited, with the scope of DOAgent stated honestly.
- [ ] A positioning subsection answers the earlier reviewer criticism by separating the data-oriented style from dataflow, Kahn process networks, Spark, databases, blackboards, and tuple spaces.
- [ ] Every bibliography entry is cited in the text, and every citation has an entry.

## Implementation Notes

`references.bib` still holds the entries from the October proposal.
Geradts was posted on 2026-12-21, is theoretical, and names an empirical demonstration as its most important next step.
Present our scripted study as that demonstration, not as the formal result.
Keep claims about incidents limited to what the sources report.
DOAgent records and exposes coordination lineage after the fact. It is not runtime containment.

## Related

- CIP: [0017](../../cip/cip0017_link-questions-two-scenarios.md)
- CIP: [0018](../../cip/cip0018_scalable-store-and-benchmarks.md)
- Paper: `doagent-paper/references.bib`

## Progress Updates

### 2026-12-23

Task created as part of the plan to finalise the paper.
Not started.
