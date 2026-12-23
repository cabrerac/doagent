---
id: "2026-12-23_write-time-loop-monitor-hook"
title: "Add an optional write-time loop monitor hook"
status: "Ready"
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
- monitoring
- scale
- session
---

# Task: Add an optional write-time loop monitor hook

## Description

Add an optional observer on `Session` that is called after each record is written.
Provide a monitor that counts writes per agent over a time window and counts repeated requests with the same content, so a runaway loop is visible while the run is going.

## Acceptance Criteria

- [ ] A session accepts an optional write observer, and no observer is attached by default.
- [ ] The provided monitor reports per-agent write rates and repeated requests.
- [ ] The monitor raises a notice when a configured threshold is passed.
- [ ] The observer does not change the records that are written.
- [ ] A failing observer does not stop the run.
- [ ] A test reproduces a repeated-request loop and shows that the monitor reports it.
- [ ] The existing test suite passes unchanged.

## Implementation Notes

Large multi-agent deployments have shown loops with tens of thousands of repeated permission requests.
The hook observes such loops. It does not prevent them, and it is not a sandbox.
Keep the hook cheap, because it runs on every write.

## Related

- CIP: [0018](../../cip/cip0018_scalable-store-and-benchmarks.md)
- Requirement: REQ-0018

## Progress Updates

### 2026-12-23

Task created from the accepted CIP-0018.
Not started.
