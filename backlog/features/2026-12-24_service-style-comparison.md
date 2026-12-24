---
id: "2026-12-24_service-style-comparison"
title: "Compare services, extended services and DOAgent on the scripted game"
status: "Ready"
priority: "High"
created: "2026-12-24"
last_updated: "2026-12-24"
category: "features"
related_cips:
- "001A"
- "0015"
owner: "Christian Cabrera"
dependencies:
- "2026-12-24_audit-questions-and-scoring"
- "2026-12-24_recording-baselines"
tags:
- backlog
- evaluation
- services
- marble
---

# Task: Compare services, extended services and DOAgent on the scripted game

## Description

Run the scripted game on three systems: MARBLE as it is, MARBLE with added traces, provenance and audit records, and DOAgent.
Ask all three the same seven questions.
Then check whether the service-style baselines give the same answers as the real service systems.
That check decides how much the paper can say about styles in the other games.

## Acceptance Criteria

- [ ] Agentic Services Computing and Agentic Service-Oriented Computing are read in full before the added fields are chosen.
- [ ] Each added field is traced to one of those papers or to service practice, and not to the DOAgent record.
- [ ] The extended version logs the reported chances, and the access rules with the time they changed.
- [ ] MARBLE as it is and DOAgent are rerun on the current code for all 18 deals.
- [ ] The three systems follow the same scripted steps.
- [ ] The components, fields and calls added to the services are counted.
- [ ] Answers, storage and recording time are compared across the three systems.
- [ ] The comparison is repeated with some logs or stores missing.
- [ ] Each service-style baseline is compared with its real service system, question by question.
- [ ] If they differ, the difference is reported and the claim for the other games is reduced.
- [ ] A tie between the extended services and DOAgent is reported as a tie.

## Implementation Notes

The MARBLE version and an optional structured trace exist from CIP-0015.
The structured trace stores each call, its payload and its parent call, and it does not store the reported chances.
The extended version starts from that trace.
The original MARBLE version stays unchanged.
Joining and leaving is compared in the task on the removed fact and membership.
The design is shown and approved before the code is written.

## Related

- CIP: [001A](../../cip/cip001A_baselines-from-related-work.md)
- CIP: [0015](../../cip/cip0015_recording-policies-information-channels.md)
- Task: [Recording baselines](2026-12-24_recording-baselines.md)
- Task: [Related work](../documentation/2026-12-23_related-work-and-bib-update.md)

## Progress Updates

### 2026-12-24

Task created after CIP-001A was accepted.
