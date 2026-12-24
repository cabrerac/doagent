"""Tests for the SQLite shared data adapter."""

import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path

from doagent.analysis._resolve import resolve_run
from doagent.core import InMemorySharedData, Session, SqliteSharedData, new_record
from doagent.records import SimpleRecord


def _kinds():
    """Return one record of each common kind."""
    return [
        new_record(
            actor="agent-1",
            kind="observation",
            payload={"cell": "a1"},
            provenance={"created_by": "env", "derived_from": []},
            accountability={"owner": "env"},
            audience=["agent-1"],
        ),
        new_record(
            actor="agent-1",
            kind="agent_update",
            payload={"decision": {"request": {"inputs": {}}}},
            provenance={"created_by": "agent-1", "derived_from": ["obs-1"]},
            accountability={"owner": "agent-1"},
        ),
        new_record(
            actor="env",
            kind="outcome",
            payload={"state": {"n": 1}},
            provenance={"created_by": "env"},
        ),
        new_record(
            actor="env",
            kind="trace",
            payload={
                "from_id": "out-0",
                "to_id": "out-1",
                "enabled_by_id": "upd-1",
                "relation": "transition",
            },
            provenance={"created_by": "env", "derived_from": ["out-0", "upd-1"]},
        ),
        new_record(
            actor="agent-1",
            kind="explanation",
            payload={"decision_id": "upd-1", "summary": "moved"},
            provenance={"created_by": "agent-1", "derived_from": ["upd-1"]},
        ),
    ]


class TestSqliteSharedData(unittest.TestCase):
    def test_repeated_source_ids_are_stored_once_as_links(self):
        with tempfile.TemporaryDirectory() as folder:
            store = SqliteSharedData(Path(folder) / "store.sqlite")
            record = new_record(
                actor="a", kind="note", payload={}, provenance={"derived_from": ["x", "x", "y"]},
            )
            store.write(record)
            self.assertEqual(store.read(record.id), record)
            links = store._conn.execute("SELECT target_id FROM links ORDER BY target_id").fetchall()
            self.assertEqual([row[0] for row in links], ["x", "y"])
            store.close()

    def test_a_failed_group_stores_no_record(self):
        with tempfile.TemporaryDirectory() as folder:
            store = SqliteSharedData(Path(folder) / "store.sqlite")
            good = new_record(actor="a", kind="note", payload={})
            bad = new_record(actor="a", kind="note", payload={"value": object()})
            with self.assertRaises(TypeError):
                store.write_many([good, bad])
            self.assertEqual(list(store.list()), [])
            store.close()

    def test_round_trip_every_kind(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "store.sqlite"
            adapter = SqliteSharedData(path)
            records = _kinds()
            for record in records:
                adapter.write(record)
            for record in records:
                fetched = adapter.read(record.id)
                self.assertIsInstance(fetched, SimpleRecord)
                self.assertEqual(fetched, record)
            self.assertEqual(list(adapter.list()), records)
            adapter.close()

    def test_wal_mode_and_indexes(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "store.sqlite"
            adapter = SqliteSharedData(path)
            adapter.write(new_record(actor="a", kind="note", payload={"n": 1}))
            adapter.close()
            conn = sqlite3.connect(path)
            mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
            self.assertEqual(mode.lower(), "wal")
            index_sql = [
                row[0]
                for row in conn.execute(
                    "SELECT sql FROM sqlite_master WHERE type = 'index' AND sql IS NOT NULL"
                )
            ]
            joined = " ".join(index_sql).lower()
            self.assertIn("kind, timestamp", joined)
            self.assertIn("kind, actor, timestamp", joined)
            self.assertIn("links(record_id)", joined.replace(" ", ""))
            self.assertIn("links(target_id)", joined.replace(" ", ""))
            unique = conn.execute(
                "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'records'"
            ).fetchone()[0]
            self.assertIn("UNIQUE", unique.upper())
            plan = conn.execute(
                "EXPLAIN QUERY PLAN SELECT * FROM records WHERE id = ?",
                ("missing",),
            ).fetchall()
            plan_text = " ".join(str(part) for row in plan for part in row).lower()
            self.assertTrue("index" in plan_text or "unique" in plan_text)
            conn.close()

    def test_lineage_links_are_indexed(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "store.sqlite"
            adapter = SqliteSharedData(path)
            decision = new_record(
                actor="agent-1",
                kind="agent_update",
                payload={"n": 1},
                provenance={"derived_from": ["obs-1", "msg-1"]},
            )
            trace = new_record(
                actor="env",
                kind="trace",
                payload={
                    "from_id": "out-0",
                    "to_id": "out-1",
                    "enabled_by_id": decision.id,
                },
            )
            adapter.write(decision)
            adapter.write(trace)
            adapter.close()
            conn = sqlite3.connect(path)
            rows = conn.execute(
                "SELECT relation, target_id FROM links WHERE record_id = ? ORDER BY relation, target_id",
                (decision.id,),
            ).fetchall()
            self.assertEqual(
                rows,
                [("derived_from", "msg-1"), ("derived_from", "obs-1")],
            )
            trace_rows = {
                (relation, target)
                for relation, target in conn.execute(
                    "SELECT relation, target_id FROM links WHERE record_id = ?",
                    (trace.id,),
                )
            }
            self.assertEqual(
                trace_rows,
                {
                    ("from_id", "out-0"),
                    ("to_id", "out-1"),
                    ("enabled_by_id", decision.id),
                },
            )
            plan = conn.execute(
                "EXPLAIN QUERY PLAN SELECT record_id FROM links WHERE target_id = ?",
                ("obs-1",),
            ).fetchall()
            plan_text = " ".join(str(part) for row in plan for part in row).lower()
            self.assertIn("index", plan_text)
            conn.close()

    def test_adapter_does_not_keep_records_in_memory(self):
        with tempfile.TemporaryDirectory() as folder:
            adapter = SqliteSharedData(Path(folder) / "store.sqlite")
            for index in range(200):
                adapter.write(new_record(actor="a", kind="note", payload={"n": index}))
            self.assertFalse(hasattr(adapter, "_collections"))
            self.assertFalse(hasattr(adapter, "_records"))
            self.assertEqual(len(list(adapter.list())), 200)
            adapter.close()

    def test_pages_match_list(self):
        memory = InMemorySharedData()
        with tempfile.TemporaryDirectory() as folder:
            adapter = SqliteSharedData(Path(folder) / "store.sqlite")
            records = []
            for index in range(5):
                record = new_record(actor="a", kind="note", payload={"n": index})
                memory.write(record)
                adapter.write(record)
                records.append(record)
            first, cursor = adapter.page(limit=2)
            rest, cursor = adapter.page(limit=10, cursor=cursor)
            self.assertEqual(first + rest, records)
            self.assertIsNone(cursor)
            self.assertEqual(list(adapter.list()), list(memory.list()))
            adapter.close()

    def test_concurrent_writers_keep_every_record(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "store.sqlite"
            SqliteSharedData(path).close()
            errors = []

            def writer(prefix):
                try:
                    adapter = SqliteSharedData(path)
                    for index in range(40):
                        adapter.write(
                            new_record(
                                actor=prefix,
                                kind="note",
                                payload={"n": index},
                                record_id=f"{prefix}-{index}",
                            )
                        )
                    adapter.close()
                except Exception as exc:
                    errors.append(exc)

            threads = [
                threading.Thread(target=writer, args=("a",)),
                threading.Thread(target=writer, args=("b",)),
            ]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            self.assertEqual(errors, [])
            adapter = SqliteSharedData(path)
            ids = {record.id for record in adapter.list()}
            adapter.close()
            expected = {f"a-{index}" for index in range(40)} | {f"b-{index}" for index in range(40)}
            self.assertEqual(ids, expected)

    def test_from_config_accepts_sqlite_path(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "store.sqlite"
            session = Session.from_config({
                "shared_data": {"type": "sqlite", "path": str(path)},
            })
            record = new_record(actor="a", kind="note", payload={"n": 1})
            session._shared_data.write(record)
            self.assertEqual(session._shared_data.read(record.id), record)
            session.close()
            self.assertTrue(path.is_file())

    def test_from_config_scenario_creates_store_and_analysis_reads_it(self):
        with tempfile.TemporaryDirectory() as folder:
            session = Session.from_config({
                "shared_data": {"type": "sqlite"},
                "scenario_name": "scale",
                "output_base": folder,
            })
            record = new_record(actor="a", kind="outcome", payload={"n": 1})
            session._shared_data.write(record)
            run_id = session.run_id
            session.close()
            resolved = resolve_run(run_id, output_base=folder)
            outcomes = resolved.inspect("outcome")
            self.assertEqual(len(outcomes), 1)
            self.assertEqual(outcomes[0].id, record.id)
            resolved._adapter.close()


if __name__ == "__main__":
    unittest.main()
