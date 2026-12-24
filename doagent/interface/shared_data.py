"""Shared data interfaces and record envelope."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Optional, Protocol, Sequence, Tuple


from ..records import SimpleRecord


@dataclass(frozen=True)
class ReadScope:
    """Which records one reader may read.

    A record is allowed when its author is allowed and its audience admits the reader.
    An empty audience admits every reader, and an author may always read its own audience.

    Attributes:
        reader: Id of the agent that reads.
        authors: Authors the reader may read.
            None allows every author.
        own_kinds: Kinds of its own records the reader may also read.
            It adds to authors, and it matters only when authors leaves the reader out.
    """

    reader: str
    authors: Optional[Tuple[str, ...]] = None
    own_kinds: Tuple[str, ...] = ()

    def allows(self, record: SimpleRecord) -> bool:
        """Return whether the reader may read this record.

        Args:
            record: Record to check.

        Returns:
            True when both the author and the audience allow it.
        """
        own = record.actor == self.reader
        if self.authors is not None and record.actor not in self.authors:
            if not (own and record.kind in self.own_kinds):
                return False
        return own or not record.audience or self.reader in record.audience


class SharedDataAdapter(Protocol):
    """Protocol for shared data adapters."""

    def write(self, record: SimpleRecord) -> None:
        """Persist a record to the shared data model."""

    def write_many(self, records: Sequence[SimpleRecord]) -> None:
        """Persist several records in order, together when the store can do so."""

    def read(self, record_id: str) -> Optional[SimpleRecord]:
        """Read a record by id."""

    def read_many(self, record_ids: Sequence[str]) -> list[SimpleRecord]:
        """Read several records by id, in the order given.

        Ids that are not stored are left out.
        """

    def list(self) -> Iterable[SimpleRecord]:
        """List all records in adapter order."""

    def listen(
        self,
        kind: str,
        *,
        actor: Optional[str] = None,
        since: Optional[str] = None,
        until: Optional[str] = None,
    ) -> Iterable[SimpleRecord]:
        """Yield records matching a kind with optional filters."""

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

        Omit kind to page every record in list order.
        Pass kind to page the records listen would return for the same filters.
        Pass the returned cursor back to read the next page.
        A missing cursor means no later record remains.
        """

    def ids_after(
        self,
        position: int,
        *,
        scope: Optional[ReadScope] = None,
        kinds: Optional[Sequence[str]] = None,
        limit: int = 1000,
    ) -> Tuple[list[str], int, bool]:
        """Return the ids of records stored after a position.

        The store gives every record a position when it is stored.
        Positions only grow, and a stored record keeps its position.
        A record never appears behind a position that was already returned.

        Args:
            position: Position returned by the previous call.
                Use 0 to start at the first record.
            scope: Keep only records this reader may read.
            kinds: Keep only records of these kinds.
            limit: Maximum number of ids to return.

        Returns:
            The ids in position order, the position to continue from, and whether more may remain.
        """

    def lookup_outcome_by_hash(self, state_hash: str) -> Optional[str]:
        """Return the outcome record id for an already-seen state hash.

        Adapters that do not support deduplication should return None.
        """
        return None

    def index_outcome(self, state_hash: str, outcome_id: str) -> None:
        """Store a state hash with its outcome id for deduplication lookups.

        Adapters that do not support deduplication may do nothing.
        """
