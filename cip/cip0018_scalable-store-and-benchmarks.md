---
author: "Christian Cabrera"
created: "2026-12-23"
id: "0018"
last_updated: "2026-12-23"
status: "Accepted"
compressed: false
related_requirements:
- "0018"
- "0002"
- "0016"
related_cips:
- "0002"
- "0016"
- "0017"
tags:
- cip
- shared-data
- scale
- monitoring
- evaluation
title: "Scalable Store, Online Monitors, and Scale Benchmark"
---

# CIP-0018: Scalable Store, Online Monitors, and Scale Benchmark

## Status

- [x] Proposed - Initial idea documented
- [x] Accepted - Approved, ready to start work
- [x] In Progress - Actively being implemented
- [ ] Implemented - Work complete, awaiting verification
- [ ] Closed - Verified and complete
- [ ] Rejected - Will not be implemented
- [ ] Deferred - Postponed

## Summary

This CIP extends the existing store so that DOAgent can be used in multi-agent setups larger than the current scripted and pilot runs.
It keeps the existing methods of the `SharedDataAdapter` protocol in `doagent/interface/shared_data.py` and adds bounded reads, shown records stored by reference, an indexed zero-dependency persistent adapter, indexes and safer writes for the existing adapters, and an optional write-time monitor.
It also adds a synthetic benchmark, with no model calls, that measures the store from 10 to 1,000 or more agents.

The CIP does not change the record envelope, the visibility rules, or the CIP-0016 contract that the store is the only medium.
Distributed brokers, multi-node storage, and runtime enforcement stay out of scope.

**Which requirements does this CIP address?** REQ-0018, building on REQ-0002 and REQ-0016.

## Motivation

The current adapters work for the scripted Hidden Profile study and the HiddenBench and Traitors pilots, but they have limits at scale.

- `SharedDataAdapter.list()` and `listen()` have no `limit` or `cursor`, so a reader of a large run receives every matching record.
- `FileSharedData` keeps every record in memory and rewrites each kind file on `flush()`. Nothing reaches disk before `session.close()`.
- `InMemorySharedData` is not persistent.
- `MongoSharedData.read(record_id)` tries each collection in turn with `find_one({"_record_id": record_id})`.
  `ensure_indexes()` exists but is optional, creates only single-field indexes, and covers only `agent_update`, `outcome`, and `trace`.
- There is no persistent indexed store between the in-memory JSONL files and a MongoDB server.
- Nothing observes writes as they happen, so a runaway loop is visible only after the run.

Recent reports of large multi-agent deployments, including agent teams that produced tens of thousands of repeated permission requests, show why online observation matters.

## Detailed Description

### 1. Bounded reads

Add a separate paging method to `SharedDataAdapter` that returns a page of records and a cursor for the next page.
`list()` and `listen()` return only records, so they have nowhere to return a cursor, and they stay unchanged.
A cursor is an opaque string, and passing it back returns the next page.
A missing cursor in the result means there are no more records.
Each adapter implements paging in its own way, and adapters that cannot page natively page over their current result.

`Session` offers the same paging for the records one agent may read.
Topology and audience rules apply before the limit is counted.
A page is therefore short only when no more visible records exist.
The filter must not reveal how many hidden records were skipped.

### 2. SQLite adapter

Add `SqliteSharedData`, backed by the Python standard library `sqlite3`, so it adds no dependency.
It stores one row per record, with the envelope fields as columns and the payload, provenance, accountability, and audience as JSON.
It runs in WAL mode so readers do not block the writer.
It creates indexes on `id`, on `(kind, timestamp)`, on `(kind, actor, timestamp)`, and on provenance links.
Provenance links are `provenance.derived_from`, which holds the records a decision was shown, and the trace links `from_id`, `to_id`, and `enabled_by_id`.
A link table with one row per link keeps lineage lookups indexed.
It is selectable as `shared_data.type: "sqlite"` in `Session.from_config`.

### 3. MongoDB indexes and file writes

Extend `MongoSharedData.ensure_indexes()` to every record kind that exists in the database, and add a compound index on `(actor, timestamp)`.
Keep `read(record_id)` correct, and use the `_record_id` index when it exists.
Consider a small id-to-kind map so a read by id does not try every collection.

For `FileSharedData`, document that it is meant for small runs, and make its writes safe.
Write each kind file to a temporary file and replace the target, so an interrupted flush does not leave a partial file.
Appending incrementally is optional and must not change the file format.

### 4. Write-time monitor hook

Add an optional observer on `Session` that is called after each record is written.
The default is no observer.
A provided monitor keeps per-agent write counts over a sliding time window and counts repeated requests with the same content.
When a configured threshold is passed, it emits a notice to the caller or writes a monitor record, as configured.
The hook must not block or change the recorded data, and a failing hook must not stop the run.

### 5. Synthetic scale benchmark

Add `experiments/scale/` with a generator that simulates 10, 100, and 1,000 or more agents writing records through the store, reaching 100,000 or more records, at logging levels 0, 1, and 2.
No model is called.
The benchmark measures write throughput, the latency of record and lineage queries, and the storage footprint, for each adapter under test.
It writes one timestamped folder under `output/` with a table and figures, and reruns from one command.

The adapters under test are in-memory, file, SQLite and MongoDB.
MongoDB needs a running server, and the report states its version and where it ran.
The benchmark reports storage growth with shown records stored by value and by reference.

### 6. Shown records by reference

A decision that reads the store saves the full content of every record it was shown.
The content is saved twice, in `local_knowledge` and in `decision.request.inputs`.
At levels 1 and 2 the record ids are also saved in `provenance.derived_from`.
The shown records include the agent's own earlier decisions, which hold their own copies, so the content nests across rounds.
A check rerun of the scripted Hidden Profile study on 2026-12-23 showed the mean session size at levels 1 and 2 rising from 77,012 bytes to 1,315,126 bytes after CIP-0016.

Save the ordered ids of the shown records and look up their content when it is needed.
Records are not changed after they are written, so a lookup returns what the agent was shown.
Decision replay already rebuilds its input from `provenance.derived_from`.
Decisions given an explicit observation or explicit inputs keep those values, because they have no record to point to.
The analysis views and the evaluation readers must return the same answers from the new format.
Files written in the current format stay readable.

Level 0 stores no shown-record ids today, but it does copy the content.
Under the new format, level 0 stores neither the content nor the ids.
It becomes the minimal recording case that the paper compares against.
This changes what the level 0 results mean, so rerun the scripted study and state the rule in the paper.

Settle this format before the HiddenBench campaign, the Traitors runs and the scale benchmark.
The HiddenBench pilot is measured on the commit that captured it.

## Implementation Plan

1. Store shown records by reference, with neither content nor ids at level 0.
2. Add the paging method to the protocol, to all adapters and to `Session`, with tests that `list()` and `listen()` are unchanged.
3. Implement `SqliteSharedData` with WAL mode and the indexes above, and register it in the adapter factory.
4. Extend the MongoDB indexes and make file flushes safe.
5. Build `experiments/scale/` and run the benchmark.
6. Report the results in the paper as the scale study of the evaluation.
7. Add the optional write-time observer and the loop monitor. The benchmark does not wait for it.

## Backward Compatibility

Existing calls to `list()` and `listen()` keep working because those methods do not change.
Existing adapters, record files, and session configuration keep their current meaning.
New decisions that read the store hold ids in place of copied content, so code that reads the copied content directly must look the records up.
The monitor is off unless configured.
Existing studies and demos must produce the same answers and scores.

## Testing Strategy

- Contract tests for paging on every adapter, and tests that `list()` and `listen()` are unchanged.
- A test that an agent's pages apply visibility before the limit, with no gaps or duplicates.
- Tests that a decision stored by reference replays with exactly the input it was first shown.
- A test that session size no longer nests across rounds.
- Tests that `SqliteSharedData` round-trips every record kind and uses indexes for id and lineage lookups.
- A concurrency test with several writers appending at once.
- A test that an interrupted file flush leaves the previous file intact.
- Tests that the monitor reports a repeated-request loop and that a failing monitor does not stop the session.
- A small benchmark run in the test suite to check that the benchmark command completes and writes its outputs.
- The existing test suite must pass unchanged.

## Related Requirements

- REQ-0018: Scalable Store and Online Monitors
- REQ-0002: Shared Data Model
- REQ-0016: Shared Store as the Only Medium

## Backlog Tasks

- `backlog/features/2026-12-23_shown-records-by-reference.md`
- `backlog/features/2026-12-23_bounded-reads-and-sqlite-adapter.md`
- `backlog/features/2026-12-23_mongo-indexes-and-safe-file-writes.md`
- `backlog/features/2026-12-23_write-time-loop-monitor-hook.md`
- `backlog/features/2026-12-23_synthetic-scale-benchmark.md`

## Implementation Status

- [x] Shown records stored by reference
- [x] Bounded reads through a separate paging method
- [x] `SqliteSharedData` adapter
- [x] MongoDB indexes and safe file writes
- [ ] Write-time monitor hook
- [ ] Synthetic scale benchmark

## References

- `doagent/interface/shared_data.py`, the adapter protocol.
- `doagent/core/adapters/`, the in-memory, file, MongoDB, and no-op adapters.
- CIP-0016, the store as the only medium.
- CIP-0017, the link-question evaluation that reads the store.
- `output/hidden_profile_20261030_011812`, the scripted study whose session sizes are compared above.

## Progress Updates

### 2026-12-23

CIP drafted from an inspection of the adapter protocol and the current adapters.
The scope was approved as part of the plan to finalise the paper.
Status is Accepted.

The design was then revised.
Shown records are stored by reference, and this comes before the larger evaluation runs.
Paging is a separate method, because `list()` cannot return a cursor.
MongoDB stays in the benchmark because it is a store the library ships.

Shown records by reference and paging are in place.
`SqliteSharedData` is selectable from `Session.from_config`.
MongoDB indexes cover every record kind present, and file flushes replace each kind file from a temporary file.
