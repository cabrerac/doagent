"""No-op shared data adapter for baseline / no-recording runs."""

from __future__ import annotations

from typing import Iterable, Optional, Sequence, Tuple

from ...interface.shared_data import ReadScope, SharedDataAdapter
from ...records import SimpleRecord
from ._page import check_limit, check_position, decode_cursor


class NoOpSharedData(SharedDataAdapter):
    """Shared data adapter that discards writes for baseline runs."""

    def write(self, record: SimpleRecord) -> None:
        """Discard one record."""
        return None

    def write_many(self, records: Sequence[SimpleRecord]) -> None:
        """Discard several records."""
        return None

    def read(self, record_id: str) -> Optional[SimpleRecord]:
        """Return None, because nothing is stored."""
        return None

    def read_many(self, record_ids: Sequence[str]) -> list[SimpleRecord]:
        """Return an empty list, because nothing is stored."""
        return []

    def ids_after(
        self,
        position: int,
        *,
        scope: Optional[ReadScope] = None,
        kinds: Optional[Sequence[str]] = None,
        limit: int = 1000,
    ) -> Tuple[list[str], int, bool]:
        """Return no ids and the same position."""
        del scope, kinds
        check_position(position)
        check_limit(limit)
        return [], position, False

    def list(self) -> Iterable[SimpleRecord]:
        return []

    def listen(
        self,
        kind: str,
        *,
        actor: Optional[str] = None,
        since: Optional[str] = None,
        until: Optional[str] = None,
    ) -> Iterable[SimpleRecord]:
        return []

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
        """Return an empty page."""
        del kind, actor, since, until
        check_limit(limit)
        decode_cursor(cursor)
        return [], None
