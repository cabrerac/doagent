"""File-backed shared data for small runs.

Each record kind becomes one JSONL file in the given directory.
Reads and writes use memory during a run.
flush writes every kind file once, through a temporary file and a replace.
This adapter is meant for small runs.
A large run should use a store that writes records as they arrive.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import asdict
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from ...interface.shared_data import ReadScope, SharedDataAdapter
from ...records import SimpleRecord
from ._page import ids_after_in_order, page_records

_LOCK_NAME = ".flush.lock"
_MAX_REFUSED = 500


class FileSharedData(SharedDataAdapter):
    """Shared data adapter that keeps records in memory and persists on flush.

    Opening an existing directory loads its JSONL files into memory.
    This adapter is meant for small runs.
    """

    def __init__(self, directory: str | Path) -> None:
        """Initialise the adapter with a directory path.

        Args:
            directory:
                Directory where kind files are stored.
                Created on the first flush if it does not exist.
        """
        self._dir = Path(directory)
        self._collections: Dict[str, Dict[str, SimpleRecord]] = {}
        self._insertion_order: list[str] = []
        self._id_to_kind: Dict[str, str] = {}
        self._state_index: Dict[str, str] = {}
        self._dirty = False
        self._load()

    def _kind_path(self, kind: str) -> Path:
        """Return the JSONL path for one record kind.

        Args:
            kind:
                Record kind name.

        Returns:
            Path of that kind file under the adapter directory.
        """
        return self._dir / f"{kind}.jsonl"

    def _store(self, record: SimpleRecord) -> None:
        """Add a record to the in-memory collections.

        Args:
            record:
                Record to store.
        """
        kind = record.kind
        if kind not in self._collections:
            self._collections[kind] = {}
        if record.id not in self._id_to_kind:
            self._insertion_order.append(record.id)
        self._collections[kind][record.id] = record
        self._id_to_kind[record.id] = kind

    def _load(self) -> None:
        """Load existing JSONL files from the directory into memory."""
        if not self._dir.exists():
            return
        loaded: List[SimpleRecord] = []
        for path in self._dir.glob("*.jsonl"):
            loaded.extend(self._read_file(path))
        loaded.sort(key=lambda record: record.timestamp)
        for record in loaded:
            self._store(record)
        self._dirty = False

    def _merge_from_disk(self) -> None:
        """Add records already on disk that this adapter has not loaded."""
        if not self._dir.exists():
            return
        loaded: List[SimpleRecord] = []
        for path in self._dir.glob("*.jsonl"):
            loaded.extend(self._read_file(path))
        loaded.sort(key=lambda record: record.timestamp)
        for record in loaded:
            if record.id not in self._id_to_kind:
                self._store(record)

    def write(self, record: SimpleRecord) -> None:
        """Store a record in memory.

        Args:
            record:
                Record to keep until flush.
        """
        self._store(record)
        self._dirty = True

    def write_many(self, records: Sequence[SimpleRecord]) -> None:
        """Store several records in memory, in order.

        Args:
            records:
                Records to keep until flush.
        """
        for record in records:
            self.write(record)

    def flush(self) -> None:
        """Write the in-memory records to one JSONL file per kind.

        Each kind file is written to a temporary file and then replaced.
        An interrupted flush leaves the previous kind files intact.
        A lock lets several writers share the same directory.
        """
        if not self._dirty:
            return
        self._dir.mkdir(parents=True, exist_ok=True)
        with _DirectoryLock(self._dir / _LOCK_NAME):
            self._merge_from_disk()
            by_kind: Dict[str, List[SimpleRecord]] = {}
            for record_id in self._insertion_order:
                kind = self._id_to_kind.get(record_id)
                if kind is None:
                    continue
                record = self._collections.get(kind, {}).get(record_id)
                if record is None:
                    continue
                by_kind.setdefault(kind, []).append(record)
            temp_paths: List[Tuple[Path, Path]] = []
            try:
                for kind, records in by_kind.items():
                    path = self._kind_path(kind)
                    temp_path = path.with_name(path.name + ".tmp")
                    with temp_path.open("w", encoding="utf-8") as handle:
                        for record in records:
                            handle.write(json.dumps(asdict(record), sort_keys=True) + "\n")
                        handle.flush()
                        os.fsync(handle.fileno())
                    temp_paths.append((temp_path, path))
                for temp_path, path in temp_paths:
                    os.replace(temp_path, path)
            except Exception:
                for temp_path, _path in temp_paths:
                    if temp_path.exists():
                        temp_path.unlink()
                raise
        self._dirty = False

    def read(self, record_id: str) -> Optional[SimpleRecord]:
        """Return a record by id if it is in memory.

        Args:
            record_id:
                Record id to look up.

        Returns:
            The record, or None if it is not stored.
        """
        kind = self._id_to_kind.get(record_id)
        if kind is None:
            return None
        return self._collections.get(kind, {}).get(record_id)

    def read_many(self, record_ids: Sequence[str]) -> List[SimpleRecord]:
        """Return the stored records with these ids.

        Args:
            record_ids:
                Record ids to look up.

        Returns:
            The records in the order given, without the ids that are not stored.
        """
        found = (self.read(record_id) for record_id in record_ids)
        return [record for record in found if record is not None]

    def ids_after(
        self,
        position: int,
        *,
        scope: Optional[ReadScope] = None,
        kinds: Optional[Sequence[str]] = None,
        limit: int = 1000,
    ) -> Tuple[List[str], int, bool]:
        """Return the ids of records stored after a position.

        Positions follow the order of this adapter's memory.
        They are not kept in the files, so do not reuse one after a reload.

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
        return ids_after_in_order(
            self._insertion_order, self.read, position,
            scope=scope, kinds=kinds, limit=limit,
        )

    def list(self) -> Iterable[SimpleRecord]:
        """Return records in insertion order.

        Returns:
            Every stored record.
        """
        results: List[SimpleRecord] = []
        for record_id in self._insertion_order:
            kind = self._id_to_kind.get(record_id)
            if kind is None:
                continue
            record = self._collections.get(kind, {}).get(record_id)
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
            Matching records from memory.
        """
        records = list(self._collections.get(kind, {}).values())
        if actor is not None:
            records = [record for record in records if record.actor == actor]
        if since is not None:
            records = [record for record in records if record.timestamp >= since]
        if until is not None:
            records = [record for record in records if record.timestamp <= until]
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
        """Return the outcome id for an already-seen state hash.

        Args:
            state_hash:
                Hash of an environment state.

        Returns:
            The stored outcome id, or None if this state has not been seen.
        """
        return self._state_index.get(state_hash)

    def index_outcome(self, state_hash: str, outcome_id: str) -> None:
        """Remember the outcome id for a state hash.

        Args:
            state_hash:
                Hash of an environment state.
            outcome_id:
                Id of the outcome record that produced that state.
        """
        self._state_index[state_hash] = outcome_id

    @staticmethod
    def _read_file(path: Path) -> List[SimpleRecord]:
        """Read one JSONL file into record objects.

        Args:
            path:
                File to read.

        Returns:
            Records from that file, in file order.
        """
        records: List[SimpleRecord] = []
        with path.open("r", encoding="utf-8") as handle:
            for line in handle:
                data = json.loads(line)
                data.setdefault("accountability", {})
                records.append(SimpleRecord(**data))
        return records


class _DirectoryLock:
    """Exclusive lock on one directory, held for the duration of a flush."""

    def __init__(self, path: Path) -> None:
        """Prepare a lock file path.

        Args:
            path:
                Lock file to create in the records directory.
        """
        self._path = path
        self._handle = None
        self._refused = 0

    def __enter__(self) -> "_DirectoryLock":
        """Acquire the lock, and wait while another writer holds it.

        Returns:
            This lock.
        """
        while not self._try_acquire():
            time.sleep(0.01)
        return self

    def _try_acquire(self) -> bool:
        """Try to take the lock once.

        The holder removes the lock file on release.
        A lock on a file that was removed in the meantime does not count.

        Returns:
            True if this writer now holds the lock on the current lock file.
        """
        try:
            handle = self._path.open("a+b")
        except PermissionError:
            # Windows briefly refuses to open a file that is being removed.
            self._refused += 1
            if os.name != "nt" or self._refused > _MAX_REFUSED:
                raise
            return False
        try:
            if os.name == "nt":
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
                held = os.fstat(handle.fileno())
                current = os.stat(self._path)
                if (held.st_dev, held.st_ino) != (current.st_dev, current.st_ino):
                    handle.close()
                    return False
        except (FileNotFoundError, PermissionError, BlockingIOError):
            handle.close()
            return False
        self._handle = handle
        return True

    def __exit__(self, exc_type, exc, tb) -> None:
        """Remove the lock file and release the lock.

        Args:
            exc_type:
                Exception type if the locked block failed.
            exc:
                Exception instance if the locked block failed.
            tb:
                Traceback if the locked block failed.
        """
        if self._handle is None:
            return
        if os.name != "nt":
            # Remove the file while still holding the lock, so a waiting writer sees it is stale.
            self._path.unlink(missing_ok=True)
            self._handle.close()
            self._handle = None
            return
        import msvcrt

        self._handle.seek(0)
        msvcrt.locking(self._handle.fileno(), msvcrt.LK_UNLCK, 1)
        self._handle.close()
        self._handle = None
        try:
            self._path.unlink()
        except OSError:
            # Windows refuses to remove a file that another writer has open.
            return
