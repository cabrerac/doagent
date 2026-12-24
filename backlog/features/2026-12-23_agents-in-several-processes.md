---
id: "2026-12-23_agents-in-several-processes"
title: "Run agents in several processes or machines"
status: "Proposed"
priority: "High"
created: "2026-12-23"
last_updated: "2026-12-24"
category: "features"
related_cips:
- "0019"
- "001A"
owner: "Christian Cabrera"
dependencies:
- "2026-12-23_local-views-and-shown-changes"
- "2026-12-24_recording-baselines"
tags:
- backlog
- shared-data
- decentralisation
- scale
---

# Task: Run agents in several processes or machines

## Description

Decentralisation is logical and physical.
Today it is logical only: the topology decides who may read whom, inside one process with one store.
This task adds the physical side in two steps.

1. Several processes share one store.
2. Each process has its own store, and reads from the stores its topology allows.

In both steps the environment writes a round record, and agents read only up to it.
The environment collects decisions and actions from the store.

## Acceptance Criteria

### Step 1: several processes, one store

- [ ] The same run gives agents the same shown records in one process and in several processes.
- [ ] Outcomes keep their links to the decisions that led to them.
- [ ] An agent that misses the timeout causes an error.

### Step 2: one store per process

- [ ] A centralised run uses one store.
- [ ] A federated run gives each agent its own store, and agents read from the store of the hub.
- [ ] A peer-to-peer run gives each agent its own store, and agents read from the stores of their peers.
- [ ] The same agent code runs in all three.
- [ ] A process checks topology and audience before it sends a record, so a private record never leaves it for the wrong reader.
- [ ] The same run gives agents the same shown records as in step 1.
- [ ] The stores can be joined after the run, and every link still resolves.
- [ ] The records and bytes sent between processes are counted.
- [ ] The seven questions of CIP-001A are asked again on the joined stores, for DOAgent and the six baselines.
- [ ] The questions are asked again with the store of one agent missing, as if that agent had left and taken it.
- [ ] Answers lost by DOAgent in that case are reported beside those lost by the baselines.

### Both steps

- [ ] The limits are stated in the docs: one machine, rounds, trusted processes, fixed membership and no recovery from a crash.
- [ ] A run on several machines is tried after both steps work on one machine.

## Implementation Notes

Step 1 alone does not decentralise the data, so the paper needs step 2 for the claim about physical decentralisation.
The design of each step is shown and approved before its code is written.
Joining and leaving across processes comes after fixed membership works.
The participation registry lives in the memory of one session, so that part needs its own design.
The test with a missing store does not need it, because the store is removed after the run.

The survey of data-oriented architecture describes this target.
Components store chunks of the shared data, use local data first, and then ask their peers.

## Related

- CIP: [0019](../../cip/cip0019_local-views-and-shared-log.md)
- CIP: [001A](../../cip/cip001A_baselines-from-related-work.md)
- Requirement: REQ-0003

## Progress Updates

### 2026-12-23

Task created.
Not started.

### 2026-12-24

Splitting the store moved into scope as step 2, and the priority was raised to High.
Not started.
Next: agree the design of step 1.
The seven questions of CIP-001A and the test with a missing store were added to step 2.
