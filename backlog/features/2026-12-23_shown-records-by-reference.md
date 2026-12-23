---
id: "2026-12-23_shown-records-by-reference"
title: "Store shown records by reference"
status: "Completed"
priority: "High"
created: "2026-12-23"
last_updated: "2026-12-23"
category: "features"
related_cips:
- "0018"
owner: "Christian Cabrera"
dependencies: []
tags:
- backlog
- shared-data
- scale
- provenance
---

# Task: Store shown records by reference

## Description

A decision that reads the store saves the full content of every record it was shown, twice.
Those records include the agent's own earlier decisions, so the copies nest across rounds.
Save the ordered ids of the shown records instead, and look up their content when it is needed.

## Acceptance Criteria

- [x] At levels 1 and 2, a decision that reads the store saves the ordered ids of the shown records and no copy of their content.
- [x] At level 0, that decision saves neither the content nor the ids.
- [x] The policy still receives the full content of the shown records at every level.
- [x] A decision given an explicit observation or explicit inputs still saves those values.
- [x] Decision replay rebuilds exactly the input the agent was first shown.
- [x] The analysis views and the evaluation readers give the same answers from the new format at levels 1 and 2.
- [x] Files written in the current format stay readable.
- [x] A test shows that session size no longer nests across rounds.
- [x] The scripted Hidden Profile study is rerun at levels 0, 1 and 2, and changed level 0 results are reported.
- [x] The existing test suite passes, and the local demos complete with their claimed files.

## Implementation Notes

The copies are in `local_knowledge` and `decision.request.inputs`.
The ids are already saved in `provenance.derived_from` at levels 1 and 2.
`Session` decision replay already reads those ids.
Before editing, list every reader of the copied content in `doagent/`, `experiments/` and `examples/`, and check which ones read decisions that came from the store.

Level 0 becomes the minimal recording case that the paper compares against.
State in the paper what level 0 leaves out.

Do not update the VM checkout until the HiddenBench pilot is measured.
Finish this change before the HiddenBench campaign, the Traitors runs and the scale benchmark.

## Related

- CIP: [0018](../../cip/cip0018_scalable-store-and-benchmarks.md)
- Requirement: REQ-0018
- Blocks: [2026-12-23_synthetic-scale-benchmark](2026-12-23_synthetic-scale-benchmark.md)

## Progress Updates

### 2026-12-23

Task created from the accepted CIP-0018.
The level 0 rule was decided: save neither the content nor the ids of shown records.
Not started.

### 2026-12-23

Implemented.
A store-backed decision now saves an empty local knowledge mapping and empty request inputs.
Levels 1 and 2 keep the shown ids in provenance.
The policy still receives a copy of the shown records.
The Hidden Profile parser reads older copies when they are present, then the shown ids, then the observation records for that player.
The HiddenBench scorer reads older copied ids when they are present, then the shown ids.
The 18-deal scripted study matched the previous pairwise scores at levels 0, 1 and 2.
Level 0 still answered the same Hidden Profile questions, because the parser can read each player's observation records.
Those records do not say which records a decision was shown.
Mean session size fell from 1,315,126 bytes to 72,618 bytes at levels 1 and 2, and from 1,213,559 bytes to 56,125 bytes at level 0.
The earlier saved study files still score.
The suite ran 452 tests.
The two known failures remain: the cost-test import and the dotenv proxy-key test.
The minimal, push and gridworld demos completed.
