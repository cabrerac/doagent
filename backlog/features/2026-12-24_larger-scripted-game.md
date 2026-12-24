---
id: "2026-12-24_larger-scripted-game"
title: "Build a larger scripted game with varied group sizes"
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
tags:
- backlog
- evaluation
- scripted-game
---

# Task: Build a larger scripted game with varied group sizes

## Description

Extend the scripted Hidden Profile game so it can run with more agents, more facts and more rounds.
The current game has three agents.
In all 18 of its deals, every agent votes for the correct option.
That leaves no wrong group decision to explain.
This task builds the larger game before the recording baselines are scored on it.

## Acceptance Criteria

- [ ] Configurations exist for several group sizes, with the fact counts and rounds to match.
- [ ] Each configuration still has a hidden profile, with no unique correct option from the shared facts alone.
- [ ] Each configuration still stops one agent from identifying the correct option alone.
- [ ] With the current three-agent configuration, the game gives the same deals and answers as today.
- [ ] Some deals end in a wrong group decision.
- [ ] The deals are counted exactly when their number allows it.
- [ ] When the deals are too many to count, a sample is fixed in advance and its uncertainty is reported.
- [ ] The exact answers of the audit questions are computable for every deal.
- [ ] The reference count does not assume that exactly one private fact favours another option.

## Implementation Notes

The number of agents, facts and rounds already comes from a configuration.
The disclosure ring is fixed for now, and joining and leaving is a later task.
The enumeration in the reference module expects one bridge fact.
A larger game may have several such facts, so either the enumeration is generalised or a fixed sample is used.
The scripted policies need no change if they only read the observation.
The design is shown and approved before the code is written.

## Related

- CIP: [001A](../../cip/cip001A_baselines-from-related-work.md)
- Task: [Questions and scoring rules](2026-12-24_audit-questions-and-scoring.md)
- Task: [Recording baselines](2026-12-24_recording-baselines.md)

## Progress Updates

### 2026-12-24

Task created after the audit questions were fixed.
