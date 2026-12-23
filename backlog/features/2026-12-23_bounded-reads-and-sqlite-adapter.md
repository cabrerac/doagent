---
id: "2026-12-23_bounded-reads-and-sqlite-adapter"
title: "Add bounded reads and a SQLite store adapter"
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
- sqlite
---

# Task: Add bounded reads and a SQLite store adapter

## Description

Add a separate paging method to `SharedDataAdapter` that returns a page of records and a cursor for the next page.
Offer the same paging on `Session` for the records one agent may read.
Add a `SqliteSharedData` adapter that persists records incrementally, uses WAL mode, and indexes record ids, kinds, actors, timestamps, and provenance links.
Make it selectable from `Session.from_config`.

## Acceptance Criteria

- [x] Every adapter offers the paging method.
- [x] `list()` and `listen()` return the same records in the same order as before.
- [x] Passing back a returned cursor yields the next page without duplicates or gaps.
- [x] A page for one agent applies topology and audience rules before the limit, so it is short only when no more visible records exist.
- [x] `SqliteSharedData` round-trips every record kind, including provenance, accountability, and audience.
- [x] The SQLite database runs in WAL mode and has indexes on `id`, `(kind, timestamp)`, `(kind, actor, timestamp)`, and the provenance links.
- [x] Memory use of the SQLite adapter does not grow with the number of stored records.
- [x] `Session.from_config` accepts `shared_data.type: "sqlite"`.
- [x] The existing test suite passes unchanged.

## Implementation Notes

The protocol is in `doagent/interface/shared_data.py`.
Use the standard library `sqlite3` module so the adapter adds no dependency.
Store provenance links in a link table with one row per link, so lineage lookups stay indexed.
The links are `provenance.derived_from` and the trace fields `from_id`, `to_id`, and `enabled_by_id`.

## Related

- CIP: [0018](../../cip/cip0018_scalable-store-and-benchmarks.md)
- Requirement: REQ-0018

## Progress Updates

### 2026-12-23

Task created from the accepted CIP-0018.
Not started.

### 2026-12-23

Paging is in place.
Every adapter has `page()`, and `Session.visible_page()` returns the records one agent may read.
`list()` and `listen()` are unchanged.
The SQLite adapter is still open.

### 2026-12-23

`SqliteSharedData` is in place.
It writes each record as it arrives, runs in WAL mode, and indexes ids, kinds, actors, timestamps, and provenance links.
`Session.from_config` accepts `shared_data.type: "sqlite"`.
The task is complete.
