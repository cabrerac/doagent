"""SQLite shared data that writes each record as it arrives.

The adapter uses the standard library sqlite3 module.
It keeps no in-memory copy of stored records.
WAL mode lets readers continue while a writer commits.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Iterable, List, Optional, Sequence, Tuple

from ...interface.shared_data import SharedDataAdapter
from ...records import SimpleRecord
from ._page import check_limit, decode_cursor, encode_cursor

_TRACE_LINKS = ("from_id", "to_id", "enabled_by_id")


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
            "INSERT INTO links (record_id, relation, target_id) VALUES (?, ?, ?)",
            self._links_for(record),
        )
        self._conn.commit()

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
        start = decode_cursor(cursor)
        sql, params = self._filter_sql(kind=kind, actor=actor, since=since, until=until)
        rows = self._conn.execute(
            sql + " ORDER BY seq LIMIT ? OFFSET ?",
            [*params, limit + 1, start],
        ).fetchall()
        records = [self._row_to_record(row) for row in rows[:limit]]
        next_cursor = encode_cursor(start + len(records)) if len(rows) > limit else None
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
        self._conn.execute(
            """
            INSERT INTO state_index (state_hash, outcome_id) VALUES (?, ?)
            ON CONFLICT(state_hash) DO UPDATE SET outcome_id=excluded.outcome_id
            """,
            (state_hash, outcome_id),
        )
        self._conn.commit()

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

        Returns:
            The SQL text without ORDER BY, and its bound values.
        """
        clauses: List[str] = []
        params: List[Any] = []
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
        derived = record.provenance.get("derived_from") or []
        if isinstance(derived, Sequence) and not isinstance(derived, (str, bytes)):
            for target in derived:
                if target:
                    links.append((record.id, "derived_from", str(target)))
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
