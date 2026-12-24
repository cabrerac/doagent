---
id: "2026-12-23_synthetic-scale-benchmark"
title: "Build and run the synthetic scale benchmark"
status: "Ready"
priority: "High"
created: "2026-12-23"
last_updated: "2026-12-23"
category: "features"
related_cips:
- "0018"
- "0019"
owner: "Christian Cabrera"
dependencies:
- "2026-12-23_bounded-reads-and-sqlite-adapter"
- "2026-12-23_mongo-indexes-and-safe-file-writes"
tags:
- backlog
- evaluation
- scale
- benchmark
---

# Task: Build and run the synthetic scale benchmark

## Description

Add `experiments/scale/` with a synthetic generator that simulates 10, 100, and 1,000 or more agents writing through the store, reaching 100,000 or more records, at logging levels 0, 1, and 2.
Measure write throughput, lineage-query latency, and storage footprint for each adapter.
The benchmark makes no model calls.

## Acceptance Criteria

- [ ] One command runs the benchmark and writes a timestamped folder under `output/`.
- [ ] The benchmark covers 10, 100, and 1,000 or more agents and 100,000 or more records.
- [ ] Logging levels 0, 1, and 2 are measured.
- [ ] Write throughput, lineage-query latency, and storage footprint are reported per adapter and per size.
- [ ] The adapters measured are in-memory, file, SQLite and MongoDB, and the MongoDB server version is reported.
- [ ] Storage growth is reported with shown records stored by value, by reference, and as changes.
- [ ] Agents that read their full view are compared with agents that read the last N records.
- [ ] The setups are one process, several processes, and several machines.
- [ ] Figures for the paper are drawn from the saved tables.
- [ ] No model call is made.

## Implementation Notes

A check rerun of the scripted Hidden Profile study on 2026-12-23 found the mean session size at levels 1 and 2 rising from 77,012 bytes to 1,315,126 bytes after CIP-0016.
Shown records are stored by value inside each decision and nest across rounds.
CIP-0018 replaces those copies with record ids.
Make that change before running the benchmark.
The benchmark should show how both formats grow with rounds and agents.

## Related

- CIP: [0018](../../cip/cip0018_scalable-store-and-benchmarks.md)
- CIP: [0019](../../cip/cip0019_local-views-and-shared-log.md)
- Requirement: REQ-0018

## Progress Updates

### 2026-12-23

Task created from the accepted CIP-0018.
Not started.
Waits on the bounded reads and the SQLite adapter, and on the MongoDB and file store changes.
Also waits on storing shown records by reference, the first step of the CIP-0018 plan.

Local views and shown lists stored as changes were added, so the benchmark now compares them too.
The setups with several processes and machines wait on `2026-12-23_agents-in-several-processes`.
