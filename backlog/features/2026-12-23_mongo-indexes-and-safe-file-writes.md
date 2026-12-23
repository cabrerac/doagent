---
id: "2026-12-23_mongo-indexes-and-safe-file-writes"
title: "Index the MongoDB store and make file writes safe"
status: "Completed"
priority: "Medium"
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
- mongodb
- file-store
---

# Task: Index the MongoDB store and make file writes safe

## Description

Extend the MongoDB indexes to every record kind and add a compound index for actor and time.
Make the file store safe to interrupt, and document that it is meant for small runs.
Make appends safe when several writers share a store.

## Acceptance Criteria

- [x] `MongoSharedData.ensure_indexes()` creates indexes for every record kind present, not only `agent_update`, `outcome`, and `trace`.
- [x] A compound index on `(actor, timestamp)` exists for each record kind.
- [x] `read(record_id)` still returns the same record and uses the `_record_id` index.
- [x] An interrupted `FileSharedData.flush()` leaves the previous kind files intact.
- [x] The file adapter documentation states its small-run scope.
- [x] Concurrent appends from several writers keep every record, with no lost or partial records.
- [x] The existing test suite passes unchanged.

## Implementation Notes

`MongoSharedData.ensure_indexes()` is in `doagent/core/adapters/mongo.py` and is not called automatically.
`FileSharedData.flush()` rewrites each kind file in place.
Writing to a temporary file and replacing the target avoids partial files.

## Related

- CIP: [0018](../../cip/cip0018_scalable-store-and-benchmarks.md)
- Requirement: REQ-0018

## Progress Updates

### 2026-12-23

Task created from the accepted CIP-0018.
Not started.

### 2026-12-23

MongoDB indexes now cover every record kind present, including a compound index on actor and timestamp.
`read(record_id)` looks up a known id in its kind collection.
File flushes write a temporary file and replace the target.
The file adapter is documented as a small-run store.
The task is complete.
