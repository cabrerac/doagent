---
id: "2026-12-24_larger-scripted-game"
title: "Build a larger scripted game with varied group sizes"
status: "Completed"
priority: "High"
created: "2026-12-24"
last_updated: "2026-12-26"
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

- [x] Configurations exist for several group sizes, with the fact counts and rounds to match.
- [x] Each configuration still has a hidden profile, with no unique correct option from the shared facts alone.
- [x] Each configuration still stops one agent from identifying the correct option alone.
- [x] With the current three-agent configuration, the game gives the same deals and answers as today.
- [x] Some deals end in a wrong group decision.
- [x] The deals are counted exactly when their number allows it.
- [x] When the deals are too many to count, a sample is fixed in advance and its uncertainty is reported.
- [x] The exact answers of the audit questions are computable for every deal.
- [x] Deal listing does not assume that exactly one private fact favours another option.

## Implementation Notes

The sizes are three, five, and ten agents.
Each size uses horizon 3.
The three-agent game stays the 18-deal reference.
Five agents list 480 deals exactly.
Ten agents use a fixed sample of 1000 deals, seed 0, and report the wrong-decision share with a 95 percent interval.
Listing allows more than one other private fact.
The information counts still follow one bridge fact.
Each size we run has exactly one.
The disclosure ring is fixed for now, and joining and leaving is a later task.
The scripted policies need no change if they only read the observation.

## Related

- CIP: [001A](../../cip/cip001A_baselines-from-related-work.md)
- Task: [Questions and scoring rules](2026-12-24_audit-questions-and-scoring.md)
- Task: [Recording baselines](2026-12-24_recording-baselines.md)

## Progress Updates

### 2026-12-24

Task created after the audit questions were fixed.

### 2026-12-26

The three sizes are in `experiments/information_flow/hidden_profile/rules.py`.
Deals are listed in `experiments/information_flow/hidden_profile/deals.py`.
The ten-agent sample is in `experiments/information_flow/hidden_profile/sample_deals.py`.
The sample wrong-decision share is 0.424, with interval 0.393 to 0.455.
