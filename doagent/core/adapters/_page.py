"""Page a sequence of records with an opaque cursor."""

from __future__ import annotations

import base64
import json
from typing import Callable, Optional, Sequence, Tuple

from ...interface.shared_data import ReadScope
from ...records import SimpleRecord

Page = Tuple[list[SimpleRecord], Optional[str]]


def check_limit(limit: int) -> None:
    """Reject a page size that is not a positive integer.

    Args:
        limit:
            Requested page size.

    Raises:
        ValueError:
            If limit is not an integer of at least 1.
    """
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise ValueError("limit must be an integer of at least 1")


def check_position(position: int) -> None:
    """Reject a position that is not zero or a positive integer.

    Args:
        position:
            Position to continue from.

    Raises:
        ValueError:
            If position is not an integer of at least 0.
    """
    if isinstance(position, bool) or not isinstance(position, int) or position < 0:
        raise ValueError("position must be an integer of at least 0")


def encode_cursor(index: int) -> str:
    """Return an opaque cursor for the place to continue from.

    Args:
        index:
            Number the store uses to find the next record.

    Returns:
        A cursor string.
    """
    payload = json.dumps({"n": index}, separators=(",", ":")).encode("ascii")
    return base64.urlsafe_b64encode(payload).decode("ascii")


def decode_cursor(cursor: Optional[str]) -> int:
    """Return the number stored in a cursor.

    Args:
        cursor:
            Cursor from a previous page.
            None starts at the first record.

    Returns:
        The number the store uses to find the next record.

    Raises:
        ValueError:
            If the cursor is not a cursor this store returned.
    """
    if cursor is None:
        return 0
    if not isinstance(cursor, str) or not cursor:
        raise ValueError("cursor is not valid")
    try:
        payload = json.loads(base64.urlsafe_b64decode(cursor.encode("ascii")))
        index = payload["n"]
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise ValueError("cursor is not valid") from exc
    if isinstance(index, bool) or not isinstance(index, int) or index < 0:
        raise ValueError("cursor is not valid")
    return index


def page_records(
    records: Sequence[SimpleRecord],
    *,
    limit: int,
    cursor: Optional[str] = None,
) -> Page:
    """Return one page of records and the cursor for the next page.

    Args:
        records:
            Records in the order pages should follow.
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
    chunk = list(records[start:start + limit])
    end = start + len(chunk)
    next_cursor = encode_cursor(end) if end < len(records) else None
    return chunk, next_cursor


def ids_after_in_order(
    order: Sequence[str],
    read: Callable[[str], Optional[SimpleRecord]],
    position: int,
    *,
    scope: Optional[ReadScope],
    kinds: Optional[Sequence[str]],
    limit: int,
) -> Tuple[list[str], int, bool]:
    """Return ids after a position from a list held in insertion order.

    Args:
        order:
            Record ids in insertion order.
        read:
            Function that returns a record by id.
        position:
            Number of ids already read.
        scope:
            Keep only records this reader may read.
        kinds:
            Keep only records of these kinds.
        limit:
            Maximum number of ids to return.

    Returns:
        The ids, the position to continue from, and whether more may remain.

    Raises:
        ValueError:
            If position or limit is not valid.
    """
    check_position(position)
    check_limit(limit)
    wanted = None if kinds is None else set(kinds)
    found: list[str] = []
    end = len(order)
    while position < end and len(found) < limit:
        record = read(order[position])
        position += 1
        if record is None or (wanted is not None and record.kind not in wanted):
            continue
        if scope is None or scope.allows(record):
            found.append(record.id)
    return found, position, position < end
