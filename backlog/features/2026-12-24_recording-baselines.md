---
id: "2026-12-24_recording-baselines"
title: "Build the six recording baselines on the scripted game"
status: "Ready"
priority: "High"
created: "2026-12-24"
last_updated: "2026-12-24"
category: "features"
related_cips:
- "001A"
owner: "Christian Cabrera"
dependencies:
- "2026-12-24_audit-questions-and-scoring"
- "2026-12-24_larger-scripted-game"
tags:
- backlog
- evaluation
- baselines
---

# Task: Build the six recording baselines on the scripted game

## Description

Build the six ways of recording listed in CIP-001A and check them on the scripted game.
They are outputs only, full trace, typed events with and without sources, signed receipts, and log position.
The same code is later used in the HiddenBench campaign, Traitors and the scale benchmark.

## Acceptance Criteria

- [ ] All six baselines are built from the same run.
- [ ] Building them does not change what any agent is shown.
- [ ] The five service-style baselines are split per agent, and the cost of joining their logs is counted.
- [ ] No baseline reads the DOAgent links or the evaluator's key when it answers.
- [ ] Each baseline answers the seven questions wherever its evidence allows it.
- [ ] Each baseline gives no answer when its evidence is removed.
- [ ] Service-style baselines may hold the reported chances and the access rules.
- [ ] The log-position baseline rebuilds the same shown lists as the stored ones, with fixed rules, changing rules and read limits.
- [ ] Bytes stored, recording time and reading cost are measured for each baseline.
- [ ] The six baselines and DOAgent are scored on all 18 deals, and ties are reported as ties.
- [ ] The interface does not depend on the scripted game, so the other studies can use it unchanged.

## Implementation Notes

The baselines are experiment code and stay out of the public library.
Each one names the paper that inspired it, and none is presented as a rerun of that system.
Tuning happens on the scripted game only.
The scripted agents call no model, so the full trace stores the input and output of each scripted decision.
The scripted numbers from CIP-0015 are older than CIP-0016, so DOAgent is scored again on the current code.
Of the 162 earlier wins, 144 depended on the reported chances.
The baselines are scored on the larger game as well as on the current three-agent game.
The design is shown and approved before the code is written.

## Related

- CIP: [001A](../../cip/cip001A_baselines-from-related-work.md)
- Task: [Questions and scoring rules](2026-12-24_audit-questions-and-scoring.md)
- Task: [Scale benchmark](2026-12-23_synthetic-scale-benchmark.md)

## Progress Updates

### 2026-12-24

Task created after CIP-001A was accepted.
