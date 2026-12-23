---
id: "0018"
title: "Scalable Store and Online Monitors"
status: "Ready"
priority: "High"
created: "2026-12-23"
last_updated: "2026-12-23"
related_tenets:
- "data-first-shared-model"
- "library-first"
- "provenance-and-accountability"
- "interpretability-and-traceability"
stakeholders:
- "agent developers"
- "auditors"
- "system operators"
- "multi-agent system researchers"
tags:
- requirements
- shared-data
- scale
- monitoring
- evaluation
---

# REQ-0018: Scalable Store and Online Monitors

## Description

A multi-agent run with many agents and many records must stay usable for the agents that write it and for the analyst who reads it afterwards.
The store must persist records without holding the whole run in memory, and it must keep that property as the run grows.
A record lookup by id, and a lookup that follows provenance links, must not scan every stored record.
A reader must be able to ask for a bounded window of records, with a limit and a cursor, instead of receiving every matching record at once.
Concurrent writers must be able to append records without losing or corrupting records.

An operator must be able to attach an optional check that runs when a record is written.
Such a check can count writes per agent or repeated requests, so that a runaway loop is visible while the run is still going.
The check is off unless it is configured, and it must not change what is recorded.

A reproducible synthetic benchmark must show how the store behaves from 10 to 1,000 or more simulated agents and with 100,000 or more records, at logging levels 0, 1, and 2.
The benchmark uses no model calls.
It reports write throughput, the latency of lineage queries, and the storage footprint.

REQ-0002 requires the shared data model.
REQ-0016 requires the store to be the only medium.
This requirement keeps both contracts and asks that they hold at the scale of current multi-agent setups, beyond the small scripted and pilot runs.

**Why this matters**: The data-first tenet says the shared model is the interface, so the interface must stay affordable when many agents share it.
Provenance and interpretability are only useful in practice if lineage questions can still be answered quickly on large runs.

**Who benefits**: Agent developers who run larger multi-agent systems, auditors and system operators who inspect those runs, and researchers who need scale evidence for the library.

## Acceptance Criteria

- [ ] A persistent store writes records incrementally, and its memory use does not grow with the number of stored records.
- [ ] Reading a record by id, and following its provenance links, uses an index rather than a scan of every record.
- [ ] A reader can request a bounded page of records and a cursor for the next page, and existing reads return the same records as before.
- [ ] A page for one agent applies the visibility rules before the limit, so it is short only when no more visible records exist.
- [ ] The stored size of a decision does not grow by copying the content of the records it was shown.
- [ ] Concurrent appends from several writers keep every record, with no lost or partial records.
- [ ] An optional write-time check can be attached to a session, reports per-agent write rates and repeated requests, and changes nothing when it is not attached.
- [ ] A synthetic benchmark with no model calls runs from 10 to 1,000 or more agents and 100,000 or more records at logging levels 0, 1, and 2.
- [ ] The benchmark reports write throughput, lineage-query latency, and storage footprint, and can be rerun from one command.
- [ ] Existing runs, demos, and studies keep their current behaviour and results.

## Notes

The current adapters already implement one shared protocol.
The in-memory and file adapters keep every record in memory, and the file adapter rewrites each kind file on flush.
The MongoDB adapter offers optional single-field indexes on three record kinds.
The scale work extends these adapters rather than replacing them.

Recent reports of large multi-agent deployments, where agent teams produced tens of thousands of repeated permission requests, motivate the online check.
The requirement is about observing such loops, not about preventing them or sandboxing agents.

Distributed brokers, multi-node storage, and runtime enforcement are out of scope for this requirement.

## References

- **Related Tenets**: data-first-shared-model, library-first, provenance-and-accountability, interpretability-and-traceability
- **Related Requirements**: REQ-0002, REQ-0007, REQ-0008, REQ-0016, REQ-0017
- **Design**: CIP-0018

## Progress Updates

### 2026-12-23

Requirement drafted after the store adapters were inspected for scale limits.
The scope was approved as part of the plan to finalise the paper.
Status is Ready.
CIP-0018 holds the design, and four backlog tasks carry the work.
