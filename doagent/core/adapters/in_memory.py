"""In-memory shared data adapter: one collection per record kind."""

from __future__ import annotations

from typing import Dict, Iterable, Optional, Sequence, Tuple

from ...interface.shared_data import ReadScope, SharedDataAdapter
from ...records import SimpleRecord
from ._page import ids_after_in_order, page_records


class InMemorySharedData(SharedDataAdapter):
    """In-memory adapter using one collection per record kind.

    Each record kind, such as agent_update, outcome or trace, has its own dict.
    Reading one kind with listen does not touch the others.
    """

    def __init__(self) -> None:
        """Initialise an empty in-memory store."""
        self._collections: Dict[str, Dict[str, SimpleRecord]] = {}
        self._insertion_order: list[str] = []
        self._id_to_kind: Dict[str, str] = {}
        self._state_index: Dict[str, str] = {}

    def write(self, record: SimpleRecord) -> None:
        """Store a record in its kind's collection."""
        kind = record.kind
        if kind not in self._collections:
            self._collections[kind] = {}
        self._collections[kind][record.id] = record
        if record.id not in self._id_to_kind:
            self._insertion_order.append(record.id)
        self._id_to_kind[record.id] = kind

    def write_many(self, records: Sequence[SimpleRecord]) -> None:
        """Store several records in order."""
        for record in records:
            self.write(record)

    def read(self, record_id: str) -> Optional[SimpleRecord]:
        """Return a record by id if present."""
        kind = self._id_to_kind.get(record_id)
        if kind is None:
            return None
        return self._collections.get(kind, {}).get(record_id)

    def read_many(self, record_ids: Sequence[str]) -> list[SimpleRecord]:
        """Return the stored records with these ids, in the order given."""
        found = (self.read(record_id) for record_id in record_ids)
        return [record for record in found if record is not None]

    def ids_after(
        self,
        position: int,
        *,
        scope: Optional[ReadScope] = None,
        kinds: Optional[Sequence[str]] = None,
        limit: int = 1000,
    ) -> Tuple[list[str], int, bool]:
        """Return the ids of records stored after a position."""
        return ids_after_in_order(
            self._insertion_order, self.read, position,
            scope=scope, kinds=kinds, limit=limit,
        )

    def list(self) -> Iterable[SimpleRecord]:
        """Return records in insertion order."""
        results: list[SimpleRecord] = []
        for rid in self._insertion_order:
            kind = self._id_to_kind.get(rid)
            if kind is not None:
                record = self._collections[kind].get(rid)
                if record is not None:
                    results.append(record)
        return results

    def listen(
        self,
        kind: str,
        *,
        actor: Optional[str] = None,
        since: Optional[str] = None,
        until: Optional[str] = None,
    ) -> Iterable[SimpleRecord]:
        """Yield records matching a kind with optional filters."""
        collection = self._collections.get(kind, {})
        records = list(collection.values())

        if actor is not None:
            records = [r for r in records if r.actor == actor]

        if since is not None:
            records = [r for r in records if r.timestamp >= since]

        if until is not None:
            records = [r for r in records if r.timestamp <= until]

        return records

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
        return self._state_index.get(state_hash)

    def index_outcome(self, state_hash: str, outcome_id: str) -> None:
        """Store state_hash -> outcome_id mapping."""
        self._state_index[state_hash] = outcome_id
