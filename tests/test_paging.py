"""Tests for bounded record pages."""

import tempfile
import unittest
from pathlib import Path

from doagent.core import FileSharedData, InMemorySharedData, Session, SqliteSharedData, new_record
from doagent.core.adapters import NoOpSharedData
from doagent.core.topology import Topology, TopologyConfig


def _fill(adapter, count=5):
    """Write numbered notes and return them in write order."""
    records = []
    for index in range(count):
        record = new_record(
            actor="a" if index % 2 == 0 else "b",
            kind="note",
            payload={"n": index},
        )
        adapter.write(record)
        records.append(record)
    return records


class TestAdapterPaging(unittest.TestCase):
    def test_pages_cover_list_without_gaps_or_duplicates(self):
        adapter = InMemorySharedData()
        records = _fill(adapter)
        first, cursor = adapter.page(limit=2)
        second, cursor = adapter.page(limit=2, cursor=cursor)
        third, cursor = adapter.page(limit=2, cursor=cursor)
        self.assertEqual(first + second + third, records)
        self.assertIsNone(cursor)
        self.assertEqual(list(adapter.list()), records)

    def test_kind_pages_match_listen(self):
        adapter = InMemorySharedData()
        notes = _fill(adapter, 3)
        adapter.write(new_record(actor="a", kind="task", payload={"n": 9}))
        page, cursor = adapter.page(kind="note", actor="a", limit=10)
        self.assertEqual(page, list(adapter.listen("note", actor="a")))
        self.assertIsNone(cursor)
        self.assertEqual([record.payload["n"] for record in page], [0, 2])
        self.assertEqual(notes[0], page[0])

    def test_file_adapter_pages_match_memory(self):
        memory = InMemorySharedData()
        records = _fill(memory)
        with tempfile.TemporaryDirectory() as folder:
            stored = FileSharedData(folder)
            for record in records:
                stored.write(record)
            page, cursor = stored.page(limit=2)
            rest, cursor = stored.page(limit=10, cursor=cursor)
            self.assertEqual(page + rest, list(memory.list()))
            self.assertIsNone(cursor)

    def test_sqlite_adapter_pages_match_memory(self):
        memory = InMemorySharedData()
        records = _fill(memory)
        with tempfile.TemporaryDirectory() as folder:
            stored = SqliteSharedData(Path(folder) / "store.sqlite")
            for record in records:
                stored.write(record)
            page, cursor = stored.page(limit=2)
            rest, cursor = stored.page(limit=10, cursor=cursor)
            self.assertEqual(page + rest, list(memory.list()))
            self.assertIsNone(cursor)
            stored.close()

    def test_noop_page_is_empty(self):
        page, cursor = NoOpSharedData().page(limit=3)
        self.assertEqual(page, [])
        self.assertIsNone(cursor)

    def test_bad_limit_and_cursor_are_rejected(self):
        adapter = InMemorySharedData()
        with self.assertRaises(ValueError):
            adapter.page(limit=0)
        with self.assertRaises(ValueError):
            adapter.page(limit=2, cursor="not-a-cursor")


class TestVisiblePaging(unittest.TestCase):
    def test_hidden_records_do_not_shorten_a_page(self):
        session = Session(
            InMemorySharedData(),
            topology=TopologyConfig(mode=Topology.PEER_TO_PEER),
            visibility={"a": [], "b": []},
        )
        written = []
        for index in range(6):
            record = new_record(
                actor="b" if index < 3 else "a",
                kind="note",
                payload={"n": index},
                audience=["b"] if index < 3 else ["a"],
            )
            session.shared_data.write(record)
            written.append(record)
        page, cursor = session.visible_page("a", kind="note", limit=2)
        self.assertEqual([record.payload["n"] for record in page], [3, 4])
        self.assertIsNotNone(cursor)
        last, cursor = session.visible_page("a", kind="note", limit=2, cursor=cursor)
        self.assertEqual([record.payload["n"] for record in last], [5])
        self.assertIsNone(cursor)
        self.assertEqual(
            [record.id for record in page + last],
            [record.id for record in session.visible_records("a", kind="note")],
        )

    def test_visible_pages_match_visible_records(self):
        session = Session(InMemorySharedData())
        _fill(session.shared_data, 5)
        collected = []
        cursor = None
        while True:
            page, cursor = session.visible_page("a", limit=2, cursor=cursor)
            collected.extend(page)
            if cursor is None:
                break
        self.assertEqual(collected, session.visible_records("a"))


if __name__ == "__main__":
    unittest.main()
