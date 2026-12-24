"""Helpers for tests that change the stored list of shown records."""

from doagent.records import shown_ids


def write_full_lists(records):
    """Replace stored changes with full lists, in place.

    A test can then damage one decision without changing the ones that build on it.

    Args:
        records: Every record of one run, as dicts.
    """
    by_id = {record["id"]: record for record in records}
    full = {
        record["id"]: shown_ids(record, by_id.get)
        for record in records if record["kind"] == "agent_update"
    }
    for record_id, ids in full.items():
        provenance = by_id[record_id]["provenance"]
        if provenance.pop("shown_changes", None) is not None:
            provenance["derived_from"] = ids
