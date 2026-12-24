"""MongoDB shared data adapter: one collection per record kind.

Requires pymongo:

    pip install pymongo

Usage:

    from pymongo import MongoClient
    from doagent.core.adapters import MongoSharedData

    client = MongoClient("mongodb://localhost:27017")
    shared_data = MongoSharedData(client["doagent_run_001"])

Several processes or machines can share one database.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from ...interface.shared_data import ReadScope, SharedDataAdapter
from ...records import SimpleRecord
from ._page import check_limit, check_position, decode_cursor, encode_cursor, page_records

_STATE_INDEX_COLLECTION = "_state_index"
_LOG_COLLECTION = "_log"
_FORMAT_COLLECTION = "_format"
_MAX_IDS = 10_000


class MongoSharedData(SharedDataAdapter):
    """MongoDB adapter using one collection per record kind.

    Each record kind maps to a MongoDB collection.
    A separate log gives every record its position.
    A record counts as stored once it is in the log.
    Read from the primary server, which is the default, so that no position is missed.
    """

    def __init__(self, db: Any) -> None:
        """Initialise with a pymongo Database instance.

        Args:
            db:
                A pymongo Database object.
                The adapter creates collections on first write.
        """
        self._db = db
        self._id_to_kind: Dict[str, str] = {}
        self._indexed_kinds: Set[str] = set()
        self._keeps_positions: Optional[bool] = None
        self._last_position = 0

    @property
    def keeps_positions(self) -> bool:
        """Whether this database gives its records positions.

        It is False for a database written before positions existed.
        Such a database can still be read and extended, but not with ids_after.
        """
        if self._keeps_positions is None:
            # The mark is written before the first record, so look for records first.
            has_records = bool(self._kinds())
            marked = self._db[_FORMAT_COLLECTION].find_one({"_id": "positions"}) is not None
            self._keeps_positions = marked or not has_records
        return self._keeps_positions

    def write(self, record: SimpleRecord) -> None:
        """Insert a record into its kind's collection.

        Args:
            record:
                Record to persist.
        """
        self.write_many([record])

    def write_many(self, records: Sequence[SimpleRecord]) -> None:
        """Insert several records, in order.

        Records are inserted first and then added to the log.
        If the writer stops in between, the records it did not log stay out of every list and page.

        Args:
            records:
                Records to persist.
        """
        if not records:
            return
        with_positions = self.keeps_positions
        if with_positions and self._last_position == 0:
            self._db[_FORMAT_COLLECTION].update_one(
                {"_id": "positions"}, {"$set": {"version": 1}}, upsert=True,
            )
        by_kind: Dict[str, List[Dict[str, Any]]] = {}
        for record in records:
            doc = asdict(record)
            doc["_record_id"] = doc["id"]
            by_kind.setdefault(record.kind, []).append(doc)
        for kind, docs in by_kind.items():
            if with_positions and kind not in self._indexed_kinds:
                self._db[kind].create_index("_record_id", unique=True, sparse=True)
                self._indexed_kinds.add(kind)
            self._db[kind].insert_many(docs)
        if with_positions:
            self._append_to_log(records)
        for record in records:
            self._id_to_kind[record.id] = record.kind

    def _append_to_log(self, records: Sequence[SimpleRecord]) -> None:
        """Give each record the next free position.

        The position is the document id, so two writers cannot take the same one.
        A writer that loses the race takes the next position instead.
        A position is only used when the one before it exists, so the log has no holes.
        """
        log = self._db[_LOG_COLLECTION]
        for record in records:
            entry = {
                "record_id": record.id,
                "kind": record.kind,
                "actor": record.actor,
                "timestamp": record.timestamp,
                "audience": list(record.audience),
            }
            while True:
                try:
                    log.insert_one({"_id": self._last_position + 1, **entry})
                except Exception as exc:
                    if type(exc).__name__ != "DuplicateKeyError":
                        raise
                    self._last_position = self._newest_position()
                    continue
                self._last_position += 1
                break

    def _newest_position(self) -> int:
        """Return the highest position in the log, or 0 when it is empty."""
        newest = self._db[_LOG_COLLECTION].find_one({}, {"_id": 1}, sort=[("_id", -1)])
        return int(newest["_id"]) if newest is not None else 0

    def _kinds(self) -> List[str]:
        """Return the record kinds present in the database."""
        return [name for name in self._db.list_collection_names() if not name.startswith("_")]

    def read(self, record_id: str) -> Optional[SimpleRecord]:
        """Return a record by id.

        A known id is read from its kind collection.
        That lookup uses the _record_id index when the index exists.
        An unknown id is searched across kind collections.

        Args:
            record_id:
                Record id to look up.

        Returns:
            The record, or None if it is not stored.
        """
        kind = self._id_to_kind.get(record_id)
        if kind is not None:
            doc = self._db[kind].find_one({"_record_id": record_id})
            if doc is not None:
                return self._doc_to_record(doc)
        for name in self._kinds():
            doc = self._db[name].find_one({"_record_id": record_id})
            if doc is not None:
                self._id_to_kind[record_id] = name
                return self._doc_to_record(doc)
        return None

    def read_many(self, record_ids: Sequence[str]) -> List[SimpleRecord]:
        """Return the stored records with these ids.

        Args:
            record_ids:
                Record ids to look up.

        Returns:
            The records in the order given, without the ids that are not stored.
        """
        by_kind: Dict[str, List[str]] = {}
        unknown: List[str] = []
        for record_id in record_ids:
            kind = self._id_to_kind.get(record_id)
            if kind is None:
                unknown.append(record_id)
            else:
                by_kind.setdefault(kind, []).append(record_id)
        if unknown:
            for name in self._kinds():
                by_kind.setdefault(name, []).extend(unknown)
        found: Dict[str, SimpleRecord] = {}
        for kind, ids in by_kind.items():
            for start in range(0, len(ids), _MAX_IDS):
                chunk = ids[start:start + _MAX_IDS]
                for doc in self._db[kind].find({"_record_id": {"$in": chunk}}):
                    record = self._doc_to_record(doc)
                    found[record.id] = record
                    self._id_to_kind[record.id] = kind
        return [found[record_id] for record_id in record_ids if record_id in found]

    def ids_after(
        self,
        position: int,
        *,
        scope: Optional[ReadScope] = None,
        kinds: Optional[Sequence[str]] = None,
        limit: int = 1000,
    ) -> Tuple[List[str], int, bool]:
        """Return the ids of records stored after a position.

        The database applies the filters, so skipped records are not sent.

        Args:
            position:
                Position returned by the previous call, or 0 to start.
            scope:
                Keep only records this reader may read.
            kinds:
                Keep only records of these kinds.
            limit:
                Maximum number of ids to return.

        Returns:
            The ids, the position to continue from, and whether more may remain.

        Raises:
            RuntimeError:
                If the database was written before positions existed.
        """
        check_position(position)
        check_limit(limit)
        if not self.keeps_positions:
            raise RuntimeError("this database was written before records had positions")
        last = self._newest_position()
        if last <= position:
            return [], position, False
        query: Dict[str, Any] = {"_id": {"$gt": position, "$lte": last}}
        if kinds is not None:
            query["kind"] = {"$in": list(kinds)}
        if scope is not None:
            query["$and"] = _scope_query(scope)
        entries = self._entries(query, limit)
        ids = [entry["record_id"] for entry in entries]
        if len(entries) == limit and entries[-1]["_id"] < last:
            return ids, int(entries[-1]["_id"]), True
        return ids, last, False

    def _entries(self, query: Dict[str, Any], limit: int) -> List[Dict[str, Any]]:
        """Return log entries that match a query, in position order."""
        cursor = self._db[_LOG_COLLECTION].find(query, {"record_id": 1, "kind": 1})
        entries = list(cursor.sort("_id", 1).limit(limit))
        for entry in entries:
            self._id_to_kind[entry["record_id"]] = entry["kind"]
        return entries

    def list(self) -> Iterable[SimpleRecord]:
        """Return all records in the order they were stored.

        A database written before positions existed is sorted by timestamp.
        """
        if self.keeps_positions:
            entries = self._entries({}, 0)
            return self.read_many([entry["record_id"] for entry in entries])
        records: List[SimpleRecord] = []
        for name in self._kinds():
            for doc in self._db[name].find():
                records.append(self._doc_to_record(doc))
        records.sort(key=lambda r: r.timestamp)
        return records

    def listen(
        self,
        kind: str,
        *,
        actor: Optional[str] = None,
        since: Optional[str] = None,
        until: Optional[str] = None,
    ) -> Iterable[SimpleRecord]:
        """Query the kind's collection with optional filters."""
        query = _field_query(actor=actor, since=since, until=until)
        if self.keeps_positions:
            entries = self._entries({"kind": kind, **query}, 0)
            return self.read_many([entry["record_id"] for entry in entries])
        return [
            self._doc_to_record(doc)
            for doc in self._db[kind].find(query)
        ]

    def page(
        self,
        *,
        kind: Optional[str] = None,
        actor: Optional[str] = None,
        since: Optional[str] = None,
        until: Optional[str] = None,
        limit: int = 100,
        cursor: Optional[str] = None,
    ) -> Tuple[list[SimpleRecord], Optional[str]]:
        """Return one page of records and a cursor for the next page."""
        if self.keeps_positions:
            check_limit(limit)
            query = _field_query(actor=actor, since=since, until=until)
            if kind is not None:
                query["kind"] = kind
            query["_id"] = {"$gt": decode_cursor(cursor)}
            entries = self._entries(query, limit + 1)
            records = self.read_many([entry["record_id"] for entry in entries[:limit]])
            more = len(entries) > limit
            return records, encode_cursor(int(entries[limit - 1]["_id"])) if more else None
        if kind is None:
            records = list(self.list())
            if actor is not None:
                records = [record for record in records if record.actor == actor]
            if since is not None:
                records = [record for record in records if record.timestamp >= since]
            if until is not None:
                records = [record for record in records if record.timestamp <= until]
        else:
            records = list(self.listen(kind, actor=actor, since=since, until=until))
        return page_records(records, limit=limit, cursor=cursor)

    def lookup_outcome_by_hash(self, state_hash: str) -> Optional[str]:
        """Return outcome id for an already-seen state hash, or None."""
        doc = self._db[_STATE_INDEX_COLLECTION].find_one(
            {"state_hash": state_hash},
        )
        if doc is not None:
            return doc["outcome_id"]
        return None

    def index_outcome(self, state_hash: str, outcome_id: str) -> None:
        """Store or replace the outcome id for a state hash."""
        self._db[_STATE_INDEX_COLLECTION].update_one(
            {"state_hash": state_hash},
            {"$set": {"outcome_id": outcome_id}},
            upsert=True,
        )

    def ensure_indexes(self) -> None:
        """Create indexes for every record kind present in the database.

        Call once after writes, or after opening an existing database.
        This method is not called automatically.
        Each kind collection gets a unique _record_id index, actor and timestamp indexes, and a compound index on actor and timestamp.
        """
        for name in self._kinds():
            col = self._db[name]
            col.create_index("_record_id", unique=True, sparse=True)
            col.create_index("actor")
            col.create_index("timestamp")
            col.create_index([("actor", 1), ("timestamp", 1)])
        self._db[_LOG_COLLECTION].create_index([("kind", 1), ("_id", 1)])
        self._db[_STATE_INDEX_COLLECTION].create_index(
            "state_hash", unique=True,
        )

    @staticmethod
    def _doc_to_record(doc: Dict[str, Any]) -> SimpleRecord:
        """Build a record from one stored document."""
        doc.pop("_id", None)
        doc.pop("_record_id", None)
        doc.setdefault("accountability", {})
        return SimpleRecord(**doc)


def _field_query(
    *,
    actor: Optional[str],
    since: Optional[str],
    until: Optional[str],
) -> Dict[str, Any]:
    """Return a query for the optional author and time filters."""
    query: Dict[str, Any] = {}
    if actor is not None:
        query["actor"] = actor
    timestamps: Dict[str, str] = {}
    if since is not None:
        timestamps["$gte"] = since
    if until is not None:
        timestamps["$lte"] = until
    if timestamps:
        query["timestamp"] = timestamps
    return query


def _scope_query(scope: ReadScope) -> List[Dict[str, Any]]:
    """Return the author and audience rules of one reader as query conditions."""
    conditions: List[Dict[str, Any]] = []
    if scope.authors is not None:
        authors: Dict[str, Any] = {"actor": {"$in": list(scope.authors)}}
        if scope.own_kinds:
            own = {"actor": scope.reader, "kind": {"$in": list(scope.own_kinds)}}
            authors = {"$or": [authors, own]}
        conditions.append(authors)
    conditions.append({"$or": [
        {"audience": {"$size": 0}},
        {"actor": scope.reader},
        {"audience": scope.reader},
    ]})
    return conditions
