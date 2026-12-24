# DOAgent Adapter Contract

This document specifies the contract that `SharedDataAdapter` implementations must fulfil. It covers the core CRUD interface, the collection-per-kind storage model, the state deduplication extension, and guidance for different storage backends.

---

## 1. Core Interface

Every adapter implements the `SharedDataAdapter` protocol:

| Method | Signature | Required | Description |
|--------|-----------|----------|-------------|
| `write` | `(record: SimpleRecord) -> None` | Yes | Persist a record. |
| `write_many` | `(records) -> None` | No | Persist several records in order, together when the store can do so. |
| `read` | `(record_id: str) -> Optional[SimpleRecord]` | Yes | Retrieve a record by id. |
| `read_many` | `(record_ids) -> list[SimpleRecord]` | No | Retrieve several records, in the order asked, without the missing ones. |
| `list` | `() -> Iterable[SimpleRecord]` | Yes | Return all records, in the order they were stored. |
| `listen` | `(kind, *, actor, since, until) -> Iterable[SimpleRecord]` | Yes | Filter records by kind with optional actor/time constraints. |

| `page` | `(*, kind, actor, since, until, limit, cursor) -> (records, cursor)` | For paging | Return one bounded page and the cursor of the next one. |
| `ids_after` | `(position, *, scope, kinds, limit) -> (ids, position, more)` | No | Return the ids stored after a position. |

**Guarantees:**
- `write` is append-only. Records are immutable once written.
- `read` returns `None` for unknown ids (no exceptions).
- `list` returns records in the order they were stored, across all kinds.
- A MongoDB database written before positions existed is sorted by timestamp instead.
- `listen` filters are conjunctive (all specified constraints must match).

---

### 1.1 Positions

A store that implements `ids_after` gives every record a position when it is stored.
Positions only grow, and a stored record keeps its position.
A record never appears behind a position that was already returned.
A reader can therefore continue from its last position and miss nothing.

`scope` is a `ReadScope`, which states which authors and audiences one reader may read.
`ReadScope.allows(record)` is the reference meaning, and a database may apply the same rule in its own query.

| Adapter | Position |
|---------|----------|
| **InMemorySharedData** | Place in write order |
| **FileSharedData** | Place in memory order, not kept in the files |
| **SqliteSharedData** | The row sequence number |
| **MongoSharedData** | The document id in the `_log` collection |

A session uses positions to refresh the local view of each agent.
It needs both `ids_after` and `read_many` for that.
Without them it reads the store in full for every decision, with the same result.

---

## 2. Collection-per-Kind Storage Model

All adapters store records in **one collection per record kind** (`agent_update`, `outcome`, `trace`, etc.). This layout:

- Makes `listen(kind=...)` efficient (reads only the relevant collection/file).
- Aligns all three adapter types (in-memory, file, MongoDB) to the same conceptual model.
- Mirrors how document databases (MongoDB) naturally organise data.

| Adapter | Kind mapping |
|---------|-------------|
| **InMemorySharedData** | `Dict[kind, Dict[id, SimpleRecord]]` — one nested dict per kind |
| **FileSharedData** | `<directory>/<kind>.jsonl` — one JSONL file per kind |
| **SqliteSharedData** | One SQLite database, one row per record |
| **MongoSharedData** | One MongoDB collection per kind |

**Design alternative considered:** Single flat store (one dict / one file / one collection for all records). This was the original design. Rejected because it makes kind-scoped queries (`listen`) O(n) over all records, and does not scale when different kinds have different query patterns and indexes.

---

## 3. State Deduplication Extension

Adapters that support environment outcome deduplication implement two additional methods. All three provided adapters implement these.

| Method | Signature | Required | Description |
|--------|-----------|----------|-------------|
| `lookup_outcome_by_hash` | `(state_hash: str) -> Optional[str]` | No | Return the outcome record id for an already-seen state hash, or `None`. |
| `index_outcome` | `(state_hash: str, outcome_id: str) -> None` | No | Store a `state_hash → outcome_id` mapping. |

### 3.1 When Dedup Activates

Deduplication is **on by default** (`Session` uses `default_state_hash`). The flow:

1. `RecordWriter` calls `state_hash_fn(payload)` to compute the hash.
2. `RecordWriter` calls `adapter.lookup_outcome_by_hash(state_hash)`.
3. If the adapter returns an existing id, no new outcome is written — the trace reuses the existing outcome.
4. If not found, the outcome is written and `adapter.index_outcome(state_hash, outcome_id)` is called.

### 3.2 Hash Computation

The adapter does **not** compute the hash. The hash function is provided by the library (`default_state_hash` = SHA-256 of canonical JSON) or overridden by the user. The adapter only stores and looks up hash-to-id mappings.

### 3.3 Fallback Behaviour

Adapters that do not implement `lookup_outcome_by_hash` / `index_outcome` return `None` / no-op respectively. The `RecordWriter` checks for method presence via `getattr` before calling, so custom adapters without these methods work without error.

---

## 4. Implementation Guidance by Backend

### 4.1 In-Memory (`InMemorySharedData`)

- **Collections:** `Dict[kind, Dict[id, SimpleRecord]]`.
- **Insertion order:** Maintained via a separate `_insertion_order` list (for `list()`).
- **Id lookup:** `_id_to_kind` reverse index for O(1) `read()`.
- **Dedup index:** `Dict[str, str]` mapping `state_hash → outcome_id`.
- **Lifetime:** Single run. Lost on garbage collection.
- This is the reference implementation.

### 4.2 File-Based (`FileSharedData`)

- **Scope:** Small runs. The adapter keeps every record in memory and writes the kind files on flush.
- **Layout:** One `<kind>.jsonl` file per kind inside a directory.
- **Write:** Keep the record in memory until flush.
- **Flush:** Write each kind file to a temporary file and replace the target.
  A lock file lets several processes flush to one directory.
- **Listen:** Filter the in-memory collection for that kind.
- **List:** Return records in insertion order.
- **Read:** Look up the id in memory.
- **Dedup index:** In-memory `Dict[str, str]` for the adapter's lifetime.

**Design alternative considered:** Single `records.jsonl` file. This was the original design. Rejected to align with the collection-per-kind model and to make `listen()` efficient without scanning unrelated records.

### 4.3 SQLite (`SqliteSharedData`)

- **Layout:** One SQLite database file. Each record is one row.
- **Write:** Insert the row and its provenance links at once.
  `write_many` stores a group in one transaction, so either all of it is stored or none is.
- **Listen:** Query by kind, actor, and timestamp.
- **List:** Return records in insertion order.
- **Read:** Look up the id through the unique id index.
- **Memory:** The adapter does not keep a copy of stored records.
- **Dependency:** Python standard library `sqlite3`.

### 4.4 MongoDB (`MongoSharedData`)

- **Layout:** One MongoDB collection per kind (`agent_update`, `outcome`, `trace`).
- **Dedup index:** `_state_index` collection with `state_hash` → `outcome_id` documents.
- **Log:** The `_log` collection gives each record the next free position.
  A record counts as stored once it is in the log.
  A position is used only when the one before it exists, so two writers leave no holes.
- **Groups:** `write_many` is not a transaction.
  A writer that stops part way may store only the first records of a group.
- **Older databases:** A database written before the log existed stays readable and writable, and is read in full.
- **Indexes:** `ensure_indexes()` creates indexes for every record kind present. Each kind gets `_record_id` unique, `actor`, `timestamp`, and a compound index on `(actor, timestamp)`.
  The `_record_id` index is also created on the first write of each kind.
- **Dependency:** Requires `pymongo` (optional; import guarded by try/except).
- **Listen filters:** Translated to native MongoDB queries for efficient server-side filtering.

### 4.5 Streams (Kafka, Redis Streams)

- Records: published to a topic/stream.
- Dedup index: medium-specific. Options:
  - Compact log with hash as key (Kafka compaction).
  - Redis hash map for lookup.
  - External cache (e.g. Redis `GET`/`SET` for hash lookups alongside the stream).
- Dedup may be impractical for high-throughput streams; adapters can skip it.

---

## 5. Custom Adapters

To create a custom adapter:

1. Implement the four core methods (`write`, `read`, `list`, `listen`).
2. Optionally implement `lookup_outcome_by_hash` and `index_outcome` for dedup, `write_many` for grouped writes, and `ids_after` with `read_many` for local views.
3. The adapter is structurally typed (Python `Protocol`) — no base class inheritance required.
4. Follow the collection-per-kind pattern if applicable to your storage backend.

---

## 6. Design Decisions Log

| Decision | Chosen | Alternative | Rationale |
|----------|--------|-------------|-----------|
| Storage layout | Collection-per-kind | Single flat store | Efficient kind-scoped queries; aligns in-memory, file, and DB adapters |
| Dedup default | On (`default_state_hash`) | Opt-in | Trace graph is a core concept; linear chains are a degenerate case |
| Dedup index location | Adapter-owned | RecordWriter-owned | Adapters control their storage medium; DB adapters use native indexes |
| Default hash scope | State fields only (`observations`, `done`) | Full payload (incl. round, actions, rewards) | Same physical state at different rounds must deduplicate; transition/temporal data is not state |
| Hash computation | Library/user-provided, not adapter | Adapter-computed | Separation of concerns; adapter only stores mappings |
| MongoDB `_id` | Use Mongo's auto `_id` + store `_record_id` | Use record `id` as `_id` | Avoids conflicts with Mongo's `ObjectId` convention |

---

## References

- [Data Model Spec](data-model-spec.md) — record envelope, kinds, dedup contract (§9).
- [Library Boundaries](library-boundaries.md) — user vs library responsibilities.
- CIP-0002: Shared Data Model as Agent Interface.
