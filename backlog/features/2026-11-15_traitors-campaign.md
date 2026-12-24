---
id: "2026-11-15_traitors-campaign"
title: "Build Traitors on the store and run its pilot and campaign"
status: "Ready"
priority: "High"
created: "2026-11-15"
last_updated: "2026-12-23"
category: "features"
related_cips:
- "0017"
- "001A"
owner: "Christian Cabrera"
dependencies:
- "2026-11-15_trace-export-and-judge"
- "2026-11-15_decision-repeat"
- "2026-11-15_record-audience"
- "2026-12-24_audit-questions-and-scoring"
- "2026-12-24_recording-baselines"
tags:
- backlog
- evaluation
- traitors
---

# Task: Build Traitors on the store and run its pilot and campaign

## Description

Implement Traitors with the published rules and prompts, on our own environment.
Agents read and write only through the store.
Roles are records addressed to the agent who holds the role.
Traitor night talk is message records with a traitor-only audience.
Each run is recorded once and read three ways.
This second paper evaluation tests the same audit questions in a more complex simulation.
Measure how often an originally wrong faithful vote becomes correct when visible traitor dialogue is withheld.

## Acceptance Criteria

- [ ] The licence of the published prompts and rules is checked before the pilot.
- [ ] Faithful agents cannot read traitor night messages.
- [ ] A pilot at ten agents reports whether the withholding repeats are stable.
- [ ] Repeats compare unchanged input, visible traitor dialogue withheld, and comparable other visible dialogue withheld.
- [ ] The matching rule and replay counts are fixed before comparison.
- [ ] Wrong-to-correct rates are reported by condition, separately from switches to another faithful player.
- [ ] Audit answers are scored against independent references under the same evidence permissions.
- [ ] Accuracy, cost of answering, and cost of recording are reported for each reading.
- [ ] The call budget is fixed before the campaign.
- [ ] Werewolf is not rerun as a scored scenario.
- [ ] The six recording baselines of CIP-001A are built from the same games, with the same reading permissions.
- [ ] The baselines are used as tuned on the scripted game, with no further tuning.
- [ ] The seven questions of CIP-001A are asked of each baseline and of DOAgent.
- [ ] Private night talk stays hidden from every reader that is not allowed to see it.
- [ ] A tie with a baseline is reported as a tie.

## Implementation Notes

The published setup is ten agents, three of them traitors, with night, discussion, and vote phases.
A published run uses about 500,000 tokens.
Their agents keep memory outside any store, so their code is not the system under test.
The environment can be built now without waiting for the full HiddenBench campaign.
Run its ten-player pilot after the HiddenBench pilot.
Match the amount of other visible dialogue removed to the traitor dialogue removed.
Report when a matched control is unavailable.
Replay one decision without resimulating later rounds or exposing private night talk.
A correction relative to the controls is evidence of sensitivity to the dialogue removed.
It is not proof of deception, and an unchanged vote does not establish that the messages had no influence.

## Related

- [Evaluation design, measures and literature](../../cip/cip0017_link-questions-two-scenarios.md)
- [Baselines and situations from related work](../../cip/cip001A_baselines-from-related-work.md)

## Progress Updates

### 2026-11-15

Task created from the accepted CIP-0017.
Not started.
Blocked by the trace export, the decision repeat, and the audience filter.

### 2026-12-05

The trace export, decision repeat and audience filter are complete.
The comparison now distinguishes a corrected vote from an arbitrary change of target.
The environment, licence check, pilot and campaign remain open.

### 2026-12-23

Traitors is confirmed in scope for the paper as the third evaluation pillar.
It uses ten agents, private traitor-only audience records, and matched counterfactual withholding.
The immediate next step is the licence check of the published rules and prompts, before the environment is built.

### 2026-12-24

The six recording baselines and the seven questions of CIP-001A were added.
