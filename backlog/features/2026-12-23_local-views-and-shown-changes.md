---
id: "2026-12-23_local-views-and-shown-changes"
title: "Local views and shown lists stored as changes"
status: "In Progress"
priority: "High"
created: "2026-12-23"
last_updated: "2026-12-23"
category: "features"
related_cips:
- "0019"
owner: "Christian Cabrera"
dependencies:
- "2026-12-23_bounded-reads-and-sqlite-adapter"
tags:
- backlog
- shared-data
- scale
---

# Task: Local views and shown lists stored as changes

## Description

Give each agent a local view that is refreshed with only the new records.
Store the shown list of a decision as changes since the agent's previous decision.
Store the records of one environment step together.

## Acceptance Criteria

- [x] Every adapter gives records positions, and a reader can continue from one without missing a record.
- [x] Local views equal a plain filter of the store in every topology and after visibility changes.
- [x] Every stored decision rebuilds the exact list its policy received.
- [x] An agent config can limit reads by kind and to the last N records.
- [x] Analysis views and the evaluation readers accept both forms of the shown list.
- [x] Real concurrent processes lose no record on the file and SQLite stores.
- [ ] The MongoDB log is tested against a real server with several writers.

## Implementation Notes

SQLite groups are transactions.
MongoDB groups are not, so a writer that stops part way may leave the first records of a group.

## Related

- CIP: [0019](../../cip/cip0019_local-views-and-shared-log.md)

## Progress Updates

### 2026-12-23

Implemented and tested, except for the run against a real MongoDB server.
