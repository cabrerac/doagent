---
author: "Christian Cabrera"
created: "2026-12-23"
id: "0019"
last_updated: "2026-12-24"
status: "In Progress"
compressed: false
related_requirements:
- "0018"
- "0002"
- "0003"
- "0016"
related_cips:
- "0003"
- "0016"
- "0018"
- "001A"
tags:
- cip
- shared-data
- scale
- decentralisation
title: "Local Views over a Shared Log"
---

# CIP-0019: Local Views over a Shared Log

## Status

- [x] Proposed - Initial idea documented
- [x] Accepted - Approved, ready to start work
- [x] In Progress - Actively being implemented
- [ ] Implemented - Work complete, awaiting verification
- [ ] Closed - Verified and complete
- [ ] Rejected - Will not be implemented
- [ ] Deferred - Postponed

## Summary

Each agent gets a local view of the store that is refreshed with only the new records.
A decision stores the changes to its shown list instead of the full list.
The same log can then be shared by several processes or machines.
After that, each process can have its own store and read from the stores its topology allows.

**Which requirements does this CIP address?** REQ-0018, building on REQ-0002, REQ-0003 and REQ-0016.

## Motivation

After CIP-0018, a decision no longer copies the content it was shown, but two costs still grow with the run.
Every decision reads the whole visible history again.
Every decision also stores the id of every record it was shown.

A run with 20 agents and 40 rounds, with no model calls, showed both.
The time per decision with SQLite rose from 7 ms in round 1 to 389 ms in round 40.
The decisions stored 663,600 shown ids for 3,260 records.

## Detailed Description

### 1. Positions

The store gives every record a position when it is stored.
`ids_after` returns the ids stored after a position, for one reader.
SQLite uses its row sequence number.
MongoDB uses a log collection whose document id is the position.
A writer takes the next free position, and a duplicate-key error tells it that another writer was first.
A position is used only when the one before it exists, so a reader never skips a record that arrives late.

### 2. Local views

A view belongs to one agent and holds the records it may read.
It is refreshed from its last position, and rebuilt when the topology or the visibility map changes.
Agents in one session share one copy of each record.
The store stays the only medium between agents, because a view is only a copy that can be rebuilt.
Views use memory in proportion to the visible history.
An agent config can limit its reads by kind or to the last N records, which bounds the view.

### 3. Shown lists as changes

The first decision stores the full list in `derived_from`.
Later decisions store `shown_changes`, with the earlier decision, the removed ids and the added ids.
A full list returns at least every 50 decisions, and whenever changes cannot rebuild the exact order or would not be shorter.
The new field is separate, so a reader of `derived_from` never gets a partial list that looks complete.
`shown_ids` reads both forms.

Storing only "the view up to position P" would be smaller.
It was rejected because rebuilding the list would mean applying the visibility rules again later.
The result would be an inference, not a recorded fact.

### 4. Grouped writes

The records of one environment step are stored together, and so are a decision and its message.
On SQLite each group is one transaction.

### 5. Several processes or machines

This part is designed but not yet approved for implementation.
The environment writes a round record, and agents read only up to it, so timing does not change what they see.
The environment collects decisions and actions from the store.
Membership is fixed, machines are trusted, and a missed timeout is an error.
All agents still share one store, so the agents are separate but the data is not.

### 6. One store per process

This part is an outline and is not yet approved for implementation.
Decentralisation is logical and physical, and parts 1 to 5 give only the logical side for the data.
Here the topology also decides where the data lives:

- Centralised: one store for every agent.
- Federated: each agent has its own store and reads from the store of the hub.
- Peer-to-peer: each agent has its own store and reads from the stores of its peers.

An agent writes only to its own store.
The environment has its own store too, and the same reading rules apply to it.
A reader keeps one position for each store it reads, and refreshes its local view from each of them.
The process that owns a record checks topology and audience before it sends the record.
A private record therefore never leaves its process for the wrong reader.

There is no single order across stores.
Rounds give the order that matters: an agent reads only records from completed rounds or earlier turns.
Within a round, a fixed rule orders the records, so that a run can be repeated.
Record ids are unique across stores, so links between records still work.
After the run the stores are joined for analysis.

The first version runs on one machine.
It does not handle a process that crashes.
Joining and leaving across processes comes later, because the participation registry lives in one session.

## Implementation Plan

1. Positions, local views, shown lists as changes, and grouped writes, in one process.
2. Several processes that share one store.
3. One store per process, with the topology deciding who reads from whom.
4. The scale benchmark of CIP-0018, in each of these setups.
5. A run on several machines, once both setups work on one machine.

## Backward Compatibility

Files with full lists stay readable, and existing SQLite files open unchanged.
A MongoDB database written before positions existed stays readable and is read in full.
Custom adapters without the new methods keep working, without the speed gain.
Code that reads `derived_from` directly on decisions must use `shown_ids`.

## Testing Strategy

- Views equal a plain filter of the whole store, in every topology, on every adapter, while records and links change.
- Every decision rebuilds the exact list its policy received, and a repeat gets the same input in the same order.
- Several real processes write to one file directory and to one SQLite file, and no record is lost or skipped.
- The same run gives the same shown lists in one process, with one shared store, and with one store per process.
- With separate stores, a private record is never sent to an agent that may not read it.
- Hidden Profile scores do not change.

## Related Requirements

- REQ-0018: Scalable Store and Online Monitors
- REQ-0002: Shared Data Model
- REQ-0003: Decentralisation Spectrum
- REQ-0016: Shared Store as the Only Medium

## Implementation Status

- [x] Positions, local views, shown lists as changes, and grouped writes
- [ ] Several processes that share one store
- [ ] One store per process
- [ ] Scale benchmark in each setup
- [ ] A run on several machines

## References

- Tango (SOSP 2013) and Kafka Streams: local state built from a shared log.
- LangGraph DeltaChannel: checkpoints stored as changes with periodic full snapshots.
- ActiveGraph, ESAA and ScaleMAS: recent agent systems built on an event log or a shared store.

## Progress Updates

### 2026-12-23

The design was approved, and the single-process part was implemented.
MongoDB was tested with a simulated server only, so a run against a real server is still needed.

The run with 20 agents and 40 rounds was repeated.
The time per decision with SQLite in round 40 fell from 389 ms to 12 ms.
The stored shown ids fell from 663,600 to 32,970.
With memory the time per decision did not change, about 4.6 ms in round 40, because each policy still receives a copy of its whole view.
Limiting each agent to its last 50 records brought that to 0.2 ms.

### 2026-12-24

Splitting the store moved into scope as part 6, so that decentralisation is physical as well as logical.
The several-process parts still need a detailed design and approval before any code.
