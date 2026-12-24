"""Local copies of what each agent may read, kept up to date from the store.

A view can always be thrown away and rebuilt from the store.
"""

from __future__ import annotations

from collections import deque
from threading import RLock
from typing import Any, Deque, Dict, List, Optional, Tuple

from ...interface.shared_data import ReadScope
from ...records import SimpleRecord

_ViewKey = Tuple[str, Optional[Tuple[str, ...]], Optional[int]]

_BATCH = 1000


class _View:
    """What one agent may read, up to a position in the store."""

    def __init__(self, scope: ReadScope, last_n: Optional[int]) -> None:
        self.scope = scope
        self.position = 0
        self.records: Deque[SimpleRecord] = deque(maxlen=last_n)


class LocalViews:
    """Local views for the agents of one session.

    Agents in the same session share one copy of each record.
    A record is dropped when no view holds it any more.
    """

    def __init__(self, shared_data: Any) -> None:
        """Prepare empty views over one store.

        Args:
            shared_data: Store that implements ids_after and read_many.
        """
        self._shared_data = shared_data
        self._views: Dict[_ViewKey, _View] = {}
        self._pool: Dict[str, List[Any]] = {}
        self._lock = RLock()

    @staticmethod
    def supported(shared_data: Any) -> bool:
        """Return whether a store gives its records positions.

        Args:
            shared_data: Store to check.

        Returns:
            False for a custom store without positions, or a database written before they existed.
        """
        return (
            callable(getattr(shared_data, "ids_after", None))
            and callable(getattr(shared_data, "read_many", None))
            and bool(getattr(shared_data, "keeps_positions", True))
        )

    def read(
        self,
        scope: ReadScope,
        *,
        kinds: Optional[Tuple[str, ...]] = None,
        last_n: Optional[int] = None,
    ) -> List[SimpleRecord]:
        """Bring one view up to date and return its records.

        Only records stored since the previous call are read from the store.
        The view is rebuilt when the scope has changed.

        Args:
            scope: What the agent may read now.
            kinds: Keep only these kinds.
                None keeps every kind.
            last_n: Keep only the most recent records.
                None keeps every record.

        Returns:
            The records in store order.
        """
        key = (scope.reader, kinds, last_n)
        with self._lock:
            view = self._views.get(key)
            if view is not None and view.scope == scope:
                self._refresh(view, kinds)
                return list(view.records)
            rebuilt = _View(scope, last_n)
            self._refresh(rebuilt, kinds)
            self._views[key] = rebuilt
            if view is not None:
                self._release(record.id for record in view.records)
            return list(rebuilt.records)

    def _refresh(self, view: _View, kinds: Optional[Tuple[str, ...]]) -> None:
        """Add the records stored since the last refresh."""
        fresh: Deque[str] = deque(maxlen=view.records.maxlen)
        position = view.position
        more = True
        while more:
            ids, position, more = self._shared_data.ids_after(
                position, scope=view.scope, kinds=kinds, limit=_BATCH,
            )
            fresh.extend(ids)
        new_ids = list(fresh)
        missing = [record_id for record_id in new_ids if record_id not in self._pool]
        loaded: Dict[str, SimpleRecord] = {}
        for start in range(0, len(missing), _BATCH):
            for record in self._shared_data.read_many(missing[start:start + _BATCH]):
                loaded[record.id] = record
        for record_id in missing:
            if record_id not in loaded:
                raise KeyError(record_id)
        for record_id in new_ids:
            entry = self._pool.get(record_id)
            if entry is None:
                entry = [loaded[record_id], 0]
                self._pool[record_id] = entry
            if view.records.maxlen is not None and len(view.records) == view.records.maxlen:
                self._release([view.records[0].id])
            entry[1] += 1
            view.records.append(entry[0])
        view.position = position

    def _release(self, record_ids: Any) -> None:
        """Forget records that no view holds any more."""
        for record_id in record_ids:
            entry = self._pool.get(record_id)
            if entry is None:
                continue
            entry[1] -= 1
            if entry[1] <= 0:
                del self._pool[record_id]
