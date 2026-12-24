---
id: "2026-12-23_agents-in-several-processes"
title: "Run agents in several processes or machines"
status: "Proposed"
priority: "Medium"
created: "2026-12-23"
last_updated: "2026-12-23"
category: "features"
related_cips:
- "0019"
owner: "Christian Cabrera"
dependencies:
- "2026-12-23_local-views-and-shown-changes"
tags:
- backlog
- shared-data
- scale
---

# Task: Run agents in several processes or machines

## Description

Let agents in several processes or on several machines share one store.
The environment writes a round record, and agents read only up to it.
The environment collects decisions and actions from the store.

## Acceptance Criteria

- [ ] The same run gives agents the same shown records in one process, in several processes, and on several machines.
- [ ] Outcomes keep their links to the decisions that led to them.
- [ ] An agent that misses the timeout causes an error.
- [ ] Fixed membership and trusted machines are stated as limits in the docs.

## Implementation Notes

All agents share one store.
Splitting the store itself is out of scope.
This task needs approval before any code is written.

## Related

- CIP: [0019](../../cip/cip0019_local-views-and-shared-log.md)

## Progress Updates

### 2026-12-23

Task created.
Not started.
