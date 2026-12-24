"""SQLite shared data that writes each record as it arrives.

The adapter uses the standard library sqlite3 module.
It keeps no in-memory copy of stored records.
WAL mode lets readers continue while a writer commits.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from threading import RLock
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from ...interface.shared_data import ReadScope, SharedDataAdapter
from ...records import SimpleRecord
from ...records.shown import SHOWN_CHANGES
from ._page import check_limit, check_position, decode_cursor, encode_cursor

_TRACE_LINKS = ("from_id", "to_id", "enabled_by_id")
_MAX_VARIABLES = 500


class SqliteSharedData(SharedDataAdapter):
    """Shared data adapter backed by one SQLite database file.

    Each record is one row.
    Payload, provenance, accountability, and audience are stored as JSON.
    Provenance and trace links live in a separate link table.
    """

    def __init__(self, path: str | Path) -> None:
        """Open or create a SQLite store at the given path.

        Args:
            path:
                Database file path.
                Parent directories are created if they do not exist.
        """
        self._path = Path(path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = RLock()
        self._conn = sqlite3.connect(
            str(self._path),
            timeout=5.0,
            check_same_thread=False,
        )
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA busy_timeout=5000")
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._create_schema()

    def _create_schema(self) -> None:
        """Create tables and indexes if they are missing."""
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS records (
                seq INTEGER PRIMARY KEY AUTOINCREMENT,
                id TEXT NOT NULL UNIQUE,
                timestamp TEXT NOT NULL,
                actor TEXT NOT NULL,
                kind TEXT NOT NULL,
                payload TEXT NOT NULL,
                provenance TEXT NOT NULL,
                accountability TEXT NOT NULL,
                audience TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_records_kind_timestamp
                ON records(kind, timestamp);
            CREATE INDEX IF NOT EXISTS idx_records_kind_actor_timestamp
                ON records(kind, actor, timestamp);
            CREATE TABLE IF NOT EXISTS links (
                record_id TEXT NOT NULL,
                relation TEXT NOT NULL,
                target_id TEXT NOT NULL,
                PRIMARY KEY (record_id, relation, target_id)
            );
            CREATE INDEX IF NOT EXISTS idx_links_record
                ON links(record_id);
            CREATE INDEX IF NOT EXISTS idx_links_target
                ON links(target_id);
            CREATE TABLE IF NOT EXISTS state_index (
                state_hash TEXT PRIMARY KEY,
                outcome_id TEXT NOT NULL
            );
            """
        )
        self._conn.commit()

    def write(self, record: SimpleRecord) -> None:
        """Store a record and its provenance links.

        Args:
            record:
                Record to persist.
        """
        self.write_many([record])

    def write_many(self, records: Sequence[SimpleRecord]) -> None:
        """Store several records and their links in one transaction.

        Either every record is stored or none is.

        Args:
            records:
                Records to persist, in order.
        """
        if not records:
            return
        with self._lock, self._conn:
            for record in records:
                self._insert(record)

    def _insert(self, record: SimpleRecord) -> None:
        """Add one record and its links to the open transaction."""
        self._conn.execute(
            """
            INSERT INTO records (
                id, timestamp, actor, kind, payload, provenance, accountability, audience
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                timestamp=excluded.timestamp,
                actor=excluded.actor,
                kind=excluded.kind,
                payload=excluded.payload,
                provenance=excluded.provenance,
                accountability=excluded.accountability,
                audience=excluded.audience
            """,
            (
                record.id,
                record.timestamp,
                record.actor,
                record.kind,
                json.dumps(record.payload, sort_keys=True),
                json.dumps(record.provenance, sort_keys=True),
                json.dumps(record.accountability, sort_keys=True),
                json.dumps(record.audience, sort_keys=True),
            ),
        )
        self._conn.execute("DELETE FROM links WHERE record_id = ?", (record.id,))
        self._conn.executemany(
            "INSERT OR IGNORE INTO links (record_id, relation, target_id) VALUES (?, ?, ?)",
            self._links_for(record),
        )

    def read(self, record_id: str) -> Optional[SimpleRecord]:
        """Return a record by id if it is stored.

        Args:
            record_id:
                Record id to look up.

        Returns:
            The record, or None if it is not stored.
        """
        row = self._conn.execute(
            "SELECT * FROM records WHERE id = ?",
            (record_id,),
        ).fetchone()
        if row is None:
            return None
        return self._row_to_record(row)

    def read_many(self, record_ids: Sequence[str]) -> List[SimpleRecord]:
        """Return the stored records with these ids.

        Args:
            record_ids:
                Record ids to look up.

        Returns:
            The records in the order given, without the ids that are not stored.
        """
        found: Dict[str, SimpleRecord] = {}
        for start in range(0, len(record_ids), _MAX_VARIABLES):
            chunk = list(record_ids[start:start + _MAX_VARIABLES])
            marks = ",".join("?" * len(chunk))
            for row in self._conn.execute(
                f"SELECT * FROM records WHERE id IN ({marks})", chunk,
            ).fetchall():
                found[row["id"]] = self._row_to_record(row)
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

        The database applies the filters, so skipped records are not loaded.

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
        """
        check_position(position)
        check_limit(limit)
        # The lock keeps this read out of a transaction another thread may still undo.
        with self._lock:
            last = self._conn.execute("SELECT MAX(seq) FROM records").fetchone()[0] or 0
            if last <= position:
                return [], position, False
            clauses = ["seq > ?", "seq <= ?"]
            params: List[Any] = [position, last]
            if kinds is not None:
                clauses.append(_one_of("kind", kinds, params))
            if scope is not None:
                _add_scope(scope, clauses, params)
            rows = self._conn.execute(
                f"SELECT seq, id FROM records WHERE {' AND '.join(clauses)} ORDER BY seq LIMIT ?",
                [*params, limit],
            ).fetchall()
        ids = [row["id"] for row in rows]
        if len(rows) == limit and rows[-1]["seq"] < last:
            return ids, rows[-1]["seq"], True
        return ids, last, False

    def list(self) -> Iterable[SimpleRecord]:
        """Return records in insertion order.

        Returns:
            Every stored record.
        """
        rows = self._conn.execute("SELECT * FROM records ORDER BY seq").fetchall()
        return [self._row_to_record(row) for row in rows]

    def listen(
        self,
        kind: str,
        *,
        actor: Optional[str] = None,
        since: Optional[str] = None,
        until: Optional[str] = None,
    ) -> Iterable[SimpleRecord]:
        """Yield records of one kind that match the optional filters.

        Args:
            kind:
                Record kind to select.
            actor:
                If set, keep only this actor.
            since:
                If set, keep records at or after this timestamp.
            until:
                If set, keep records at or before this timestamp.

        Returns:
            Matching records in insertion order.
        """
        sql, params = self._filter_sql(kind=kind, actor=actor, since=since, until=until)
        rows = self._conn.execute(sql + " ORDER BY seq", params).fetchall()
        return [self._row_to_record(row) for row in rows]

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
        """Return one page of records and a cursor for the next page.

        Args:
            kind:
                If set, page records of this kind.
                Omit it to page every record in list order.
            actor:
                If set, keep only this actor.
            since:
                If set, keep records at or after this timestamp.
            until:
                If set, keep records at or before this timestamp.
            limit:
                Maximum number of records in the page.
            cursor:
                Cursor from the previous page.
                Omit it to start at the first record.

        Returns:
            The page, and the next cursor.
            The cursor is None when no later record remains.

        Raises:
            ValueError:
                If limit or cursor is not valid.
        """
        check_limit(limit)
        sql, params = self._filter_sql(
            kind=kind, actor=actor, since=since, until=until, after=decode_cursor(cursor),
        )
        rows = self._conn.execute(sql + " ORDER BY seq LIMIT ?", [*params, limit + 1]).fetchall()
        records = [self._row_to_record(row) for row in rows[:limit]]
        next_cursor = encode_cursor(rows[limit - 1]["seq"]) if len(rows) > limit else None
        return records, next_cursor

    def lookup_outcome_by_hash(self, state_hash: str) -> Optional[str]:
        """Return the outcome id for an already-seen state hash.

        Args:
            state_hash:
                Hash of an environment state.

        Returns:
            The stored outcome id, or None if this state has not been seen.
        """
        row = self._conn.execute(
            "SELECT outcome_id FROM state_index WHERE state_hash = ?",
            (state_hash,),
        ).fetchone()
        if row is None:
            return None
        return str(row["outcome_id"])

    def index_outcome(self, state_hash: str, outcome_id: str) -> None:
        """Remember the outcome id for a state hash.

        Args:
            state_hash:
                Hash of an environment state.
            outcome_id:
                Id of the outcome record that produced that state.
        """
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO state_index (state_hash, outcome_id) VALUES (?, ?)
                ON CONFLICT(state_hash) DO UPDATE SET outcome_id=excluded.outcome_id
                """,
                (state_hash, outcome_id),
            )

    def close(self) -> None:
        """Close the database connection."""
        if self._conn is None:
            return
        self._conn.close()
        self._conn = None

    def _filter_sql(
        self,
        *,
        kind: Optional[str],
        actor: Optional[str],
        since: Optional[str],
        until: Optional[str],
        after: int = 0,
    ) -> Tuple[str, List[Any]]:
        """Build a SELECT for records that match the given filters.

        Args:
            kind:
                Optional record kind.
            actor:
                Optional actor id.
            since:
                Optional lower timestamp bound.
            until:
                Optional upper timestamp bound.
            after:
                Keep only records stored after this position.

        Returns:
            The SQL text without ORDER BY, and its bound values.
        """
        clauses: List[str] = []
        params: List[Any] = []
        if after:
            clauses.append("seq > ?")
            params.append(after)
        if kind is not None:
            clauses.append("kind = ?")
            params.append(kind)
        if actor is not None:
            clauses.append("actor = ?")
            params.append(actor)
        if since is not None:
            clauses.append("timestamp >= ?")
            params.append(since)
        if until is not None:
            clauses.append("timestamp <= ?")
            params.append(until)
        sql = "SELECT * FROM records"
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        return sql, params

    @staticmethod
    def _links_for(record: SimpleRecord) -> List[Tuple[str, str, str]]:
        """Return provenance and trace links stored for one record.

        Args:
            record:
                Record whose links should be indexed.

        Returns:
            Tuples of record id, relation, and target id.
        """
        links: List[Tuple[str, str, str]] = []
        changes = record.provenance.get(SHOWN_CHANGES) or {}
        named = (
            ("derived_from", record.provenance.get("derived_from")),
            ("shown_base", [changes.get("base")]),
            ("shown_added", changes.get("added")),
            ("shown_removed", changes.get("removed")),
        )
        for relation, targets in named:
            if isinstance(targets, (list, tuple)):
                links.extend((record.id, relation, str(target)) for target in targets if target)
        if record.kind == "trace":
            for relation in _TRACE_LINKS:
                target = record.payload.get(relation)
                if target:
                    links.append((record.id, relation, str(target)))
        return links

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> SimpleRecord:
        """Build a record from one database row.

        Args:
            row:
                Row from the records table.

        Returns:
            The stored record.
        """
        return SimpleRecord(
            id=row["id"],
            timestamp=row["timestamp"],
            actor=row["actor"],
            kind=row["kind"],
            payload=json.loads(row["payload"]),
            provenance=json.loads(row["provenance"]),
            accountability=json.loads(row["accountability"]),
            audience=json.loads(row["audience"]),
        )


def _one_of(column: str, values: Sequence[str], params: List[Any]) -> str:
    """Return a SQL test for a column being one of some values, and add the values to params."""
    params.extend(values)
    return f"{column} IN ({','.join('?' * len(values))})"


def _add_scope(scope: ReadScope, clauses: List[str], params: List[Any]) -> None:
    """Add the author and audience rules of one reader to a query.

    Args:
        scope:
            Rules of the reader.
        clauses:
            SQL tests that are joined with AND.
        params:
            Bound values, in the order of the tests.
    """
    if scope.authors is not None:
        authors = _one_of("actor", scope.authors, params)
        if scope.own_kinds:
            params.append(scope.reader)
            own = _one_of("kind", scope.own_kinds, params)
            authors = f"({authors} OR (actor = ? AND {own}))"
        clauses.append(authors)
    clauses.append(
        "(audience = '[]' OR actor = ? OR EXISTS ("
        "SELECT 1 FROM json_each(records.audience) WHERE json_each.value = ?))"
    )
    params.extend([scope.reader, scope.reader])
