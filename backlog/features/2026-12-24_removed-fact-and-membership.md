---
id: "2026-12-24_removed-fact-and-membership"
title: "Add the removed fact and joining and leaving"
status: "Ready"
priority: "High"
created: "2026-12-24"
last_updated: "2026-12-24"
category: "features"
related_cips:
- "001A"
owner: "Christian Cabrera"
dependencies:
- "2026-12-24_recording-baselines"
- "2026-12-24_service-style-comparison"
- "2026-12-24_larger-scripted-game"
tags:
- backlog
- evaluation
- openness
---

# Task: Add the removed fact and joining and leaving

## Description

Add the two situations of CIP-001A to the scripted games.
The first removes one true fact and asks whose vote changes.
The second lets agents join and leave during a run of the larger game.

## Acceptance Criteria

### Removed fact

- [ ] The same deal runs with and without the fact, and the two runs differ only through that fact.
- [ ] The two runs give the exact set of changed votes.
- [ ] Four ways of finding that set are scored by precision, recall and number of replays: flag every later decision, follow the links, replay everything, and replay only what the links reach.
- [ ] If following the links alone does as well as replay, that is reported.

### Joining and leaving

- [ ] Agents join and leave during a run, and the reading rules change with them.
- [ ] A newcomer is tested with and without access to the earlier records.
- [ ] A leaving agent is tested with its log kept and with its log lost.
- [ ] All six baselines and DOAgent answer the seven questions in each case.
- [ ] The service systems are included if MARBLE supports joining and leaving, and the gap is reported if it does not.

## Implementation Notes

The larger game still has a fixed ring.
Joining and leaving needs a rule for who passes facts to whom when the ring changes.
The configuration checks that the profile is hidden, so removing a fact from the deal may break that check.
Decide in the design how the run without the fact is built.
Losing the records of a leaving agent can also happen to DOAgent when each process has its own store.
That case is tested in the task on agents in several processes.
The design is shown and approved before the code is written.

## Related

- CIP: [001A](../../cip/cip001A_baselines-from-related-work.md)
- Task: [Recording baselines](2026-12-24_recording-baselines.md)
- Task: [Agents in several processes](2026-12-23_agents-in-several-processes.md)

## Progress Updates

### 2026-12-24

Task created after CIP-001A was accepted.
The larger game was moved to its own task, ahead of the baselines.
