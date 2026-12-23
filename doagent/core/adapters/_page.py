"""Page a sequence of records with an opaque cursor."""

from __future__ import annotations

import base64
import json
from typing import Optional, Sequence, Tuple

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


def encode_cursor(index: int) -> str:
    """Return an opaque cursor for the next start index.

    Args:
        index:
            Index of the next record to read.

    Returns:
        A cursor string.
    """
    payload = json.dumps({"n": index}, separators=(",", ":")).encode("ascii")
    return base64.urlsafe_b64encode(payload).decode("ascii")


def decode_cursor(cursor: Optional[str]) -> int:
    """Return the start index stored in a cursor.

    Args:
        cursor:
            Cursor from a previous page.
            None starts at the first record.

    Returns:
        The start index.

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
