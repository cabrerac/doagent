"""Read and write the ids of the records shown for a decision.

A decision stores either the full list or the changes since an earlier decision.
Use shown_ids to read both forms.
"""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence

SHOWN_CHANGES = "shown_changes"
"""Provenance key that holds the changes since an earlier decision."""


def shown_changes(
    base_id: str,
    base: Sequence[str],
    current: Sequence[str],
) -> Optional[Dict[str, Any]]:
    """Describe a shown list as changes to the list of an earlier decision.

    Args:
        base_id: Id of the earlier decision.
        base: Ids shown for the earlier decision, in order.
        current: Ids shown now, in order.

    Returns:
        A dict with the base id, the removed ids and the added ids.
        None when changes cannot rebuild the same order or would not be shorter.
    """
    kept_ids = set(current)
    kept = [record_id for record_id in base if record_id in kept_ids]
    if list(current[:len(kept)]) != kept:
        return None
    removed = [record_id for record_id in base if record_id not in kept_ids]
    added = list(current[len(kept):])
    if len(removed) + len(added) >= len(current):
        return None
    return {"base": base_id, "removed": removed, "added": added}


def shown_ids(
    record: Any,
    lookup: Callable[[str], Any],
) -> Optional[List[str]]:
    """Return the ids of the records shown for one decision, in the order shown.

    Args:
        record: The decision, as a record or as a dict.
        lookup: Function from a record id to that record or dict, or None if it is missing.
            The get method of a dict keyed by id works, and so does the read method of a store.

    Returns:
        The ids, or None when the decision stores no shown records.

    Raises:
        KeyError: If an earlier decision that the list depends on is missing.
        ValueError: If the stored changes are damaged.
    """
    steps: List[Mapping[str, Any]] = []
    visited = set()
    provenance = _provenance(record)
    while True:
        full = provenance.get("derived_from")
        if isinstance(full, (list, tuple)):
            ids = [str(item) for item in full]
            break
        changes = provenance.get(SHOWN_CHANGES)
        if not isinstance(changes, Mapping):
            if not steps:
                return None
            raise ValueError("an earlier decision stores no shown records")
        base_id = changes.get("base")
        if not isinstance(base_id, str) or base_id in visited:
            raise ValueError("the stored changes do not name a valid earlier decision")
        visited.add(base_id)
        steps.append(changes)
        earlier = lookup(base_id)
        if earlier is None:
            raise KeyError(base_id)
        provenance = _provenance(earlier)
    for changes in reversed(steps):
        removed = set(changes.get("removed") or ())
        if removed:
            ids = [record_id for record_id in ids if record_id not in removed]
        ids.extend(changes.get("added") or ())
    return ids


def _provenance(record: Any) -> Mapping[str, Any]:
    """Return the provenance of a record or dict, or an empty mapping."""
    if isinstance(record, Mapping):
        found = record.get("provenance")
    else:
        found = getattr(record, "provenance", None)
    return found if isinstance(found, Mapping) else {}
