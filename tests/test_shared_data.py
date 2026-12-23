"""Tests for shared data adapters and records."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from doagent.core import FileSharedData, InMemorySharedData, new_record
from doagent.records import SimpleRecord


class TestSharedData(unittest.TestCase):
    def setUp(self) -> None:
        self.shared_data = InMemorySharedData()

    def test_write_read_round_trip(self) -> None:
        """Ensure write/read round-trip preserves the record."""
        record = new_record(
            actor="agent-1",
            kind="note",
            payload={"text": "hello"},
            provenance={
                "created_by": "agent-1",
                "derived_from": ["r1"],
                "used_tools": ["t1"],
            },
        )
        self.shared_data.write(record)

        fetched = self.shared_data.read(record.id)
        self.assertIsInstance(fetched, SimpleRecord)
        self.assertEqual(fetched, record)

    def test_list_returns_records(self) -> None:
        """Ensure list returns records in insertion order."""
        first = new_record(actor="agent-1", kind="note", payload={"n": 1})
        second = new_record(actor="agent-2", kind="note", payload={"n": 2})
        self.shared_data.write(first)
        self.shared_data.write(second)

        records = list(self.shared_data.list())
        self.assertEqual(records, [first, second])

    def test_listen_filters_by_kind(self) -> None:
        """Ensure listen filters records by kind."""
        note = new_record(actor="agent-1", kind="note", payload={"n": 1})
        task = new_record(actor="agent-2", kind="task", payload={"n": 2})
        self.shared_data.write(note)
        self.shared_data.write(task)

        records = list(self.shared_data.listen("note"))
        self.assertEqual(records, [note])

    def test_listen_filters_by_actor(self) -> None:
        """Ensure listen filters records by actor."""
        note_a = new_record(actor="agent-1", kind="note", payload={"n": 1})
        note_b = new_record(actor="agent-2", kind="note", payload={"n": 2})
        self.shared_data.write(note_a)
        self.shared_data.write(note_b)

        records = list(self.shared_data.listen("note", actor="agent-2"))
        self.assertEqual(records, [note_b])

    def test_file_adapter_parity(self) -> None:
        """Ensure file adapter parity with in-memory adapter."""
        with tempfile.TemporaryDirectory() as temp_dir:
            file_adapter = FileSharedData(temp_dir)

            first = new_record(
                actor="agent-1",
                kind="note",
                payload={"n": 1},
                provenance={
                    "created_by": "agent-1",
                    "derived_from": ["r1"],
                    "used_tools": ["t1"],
                },
            )
            second = new_record(actor="agent-2", kind="note", payload={"n": 2})
            self.shared_data.write(first)
            self.shared_data.write(second)

            file_adapter.write(first)
            file_adapter.write(second)

            self.assertEqual(list(self.shared_data.list()), list(file_adapter.list()))
            self.assertEqual(
                list(self.shared_data.listen("note")),
                list(file_adapter.listen("note")),
            )

            file_round_trip = file_adapter.read(first.id)
            self.assertIsNotNone(file_round_trip)
            self.assertEqual(file_round_trip, first)

    def test_file_adapter_writes_disk_on_flush(self) -> None:
        """Writes stay in memory until flush, then reload from disk."""
        with tempfile.TemporaryDirectory() as temp_dir:
            adapter = FileSharedData(temp_dir)
            record = new_record(actor="agent-1", kind="note", payload={"n": 1})
            adapter.write(record)
            path = Path(temp_dir) / "note.jsonl"
            self.assertFalse(path.exists())
            self.assertEqual(adapter.read(record.id), record)
            adapter.flush()
            self.assertTrue(path.is_file())
            reloaded = FileSharedData(temp_dir)
            self.assertEqual(reloaded.read(record.id), record)
            self.assertEqual(list(reloaded.list()), [record])

    def test_file_adapter_keeps_audience_on_reload(self) -> None:
        """A stored audience survives a flush and a reload."""
        with tempfile.TemporaryDirectory() as temp_dir:
            adapter = FileSharedData(temp_dir)
            record = new_record(
                actor="env", kind="note", payload={"n": 1}, audience=["agent-1"],
            )
            adapter.write(record)
            adapter.flush()
            reloaded = FileSharedData(temp_dir).read(record.id)
            self.assertEqual(reloaded, record)
            self.assertEqual(reloaded.audience, ["agent-1"])

    def test_file_adapter_reads_records_stored_without_audience(self) -> None:
        """A file whose records have no audience field loads with an empty audience."""
        with tempfile.TemporaryDirectory() as temp_dir:
            stored = {
                "id": "r1",
                "timestamp": "2026-01-01T00:00:00+00:00",
                "actor": "agent-1",
                "kind": "note",
                "payload": {"n": 1},
                "provenance": {},
            }
            path = Path(temp_dir) / "note.jsonl"
            path.write_text(json.dumps(stored) + "\n", encoding="utf-8")
            record = FileSharedData(temp_dir).read("r1")
            self.assertIsNotNone(record)
            self.assertEqual(record.audience, [])

    def test_interrupted_flush_leaves_previous_kind_files(self) -> None:
        """A failed replace keeps the kind files written by the last flush."""
        with tempfile.TemporaryDirectory() as temp_dir:
            adapter = FileSharedData(temp_dir)
            first = new_record(actor="agent-1", kind="note", payload={"n": 1})
            adapter.write(first)
            adapter.flush()
            path = Path(temp_dir) / "note.jsonl"
            previous = path.read_text(encoding="utf-8")
            adapter.write(new_record(actor="agent-1", kind="note", payload={"n": 2}))
            with patch("os.replace", side_effect=OSError("interrupted")):
                with self.assertRaises(OSError):
                    adapter.flush()
            self.assertEqual(path.read_text(encoding="utf-8"), previous)
            self.assertFalse((Path(temp_dir) / "note.jsonl.tmp").exists())

    def test_concurrent_file_writers_keep_every_record(self) -> None:
        """Two adapters sharing a directory keep both writers' records."""
        with tempfile.TemporaryDirectory() as temp_dir:
            first_writer = FileSharedData(temp_dir)
            second_writer = FileSharedData(temp_dir)
            first = new_record(actor="agent-1", kind="note", payload={"n": 1})
            second = new_record(actor="agent-2", kind="note", payload={"n": 2})
            first_writer.write(first)
            second_writer.write(second)
            first_writer.flush()
            second_writer.flush()
            reloaded = FileSharedData(temp_dir)
            ids = {record.id for record in reloaded.list()}
            self.assertEqual(ids, {first.id, second.id})


if __name__ == "__main__":
    unittest.main(verbosity=2)
