"""Tests for local views, positions and grouped writes on every store."""

import random
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path

from doagent.core import (
    FileSharedData,
    InMemorySharedData,
    RunConfig,
    Session,
    SqliteSharedData,
    new_record,
)
from doagent.core.topology import Topology, TopologyConfig
from doagent.interface.shared_data import ReadScope

try:
    import mongomock

    from doagent.core import MongoSharedData
except ImportError:
    mongomock = None

AGENTS = ("a", "b", "c", "hub")
KINDS = ("agent_update", "message", "note")


@contextmanager
def _stores():
    """Yield one empty store of every type, by name."""
    with tempfile.TemporaryDirectory() as folder:
        stores = {
            "memory": InMemorySharedData(),
            "file": FileSharedData(Path(folder) / "records"),
            "sqlite": SqliteSharedData(Path(folder) / "store.sqlite"),
        }
        if mongomock is not None:
            stores["mongo"] = MongoSharedData(mongomock.MongoClient()["run"])
        try:
            yield stores
        finally:
            stores["sqlite"].close()


def _random_record(rng):
    """Return a record with a random author, kind and audience."""
    return new_record(
        actor=rng.choice(AGENTS + ("env",)),
        kind=rng.choice(KINDS),
        payload={"n": rng.random()},
        audience=rng.choice([[], [], ["a"], ["b", "c"], ["hub"]]),
    )


def _ids(records):
    return [record.id for record in records]


class PositionTests(unittest.TestCase):
    def test_ids_after_matches_a_plain_filter_in_small_steps(self):
        scopes = (
            None,
            ReadScope("a"),
            ReadScope("a", ("a", "b")),
            ReadScope("a", ("hub",), ("agent_update", "message")),
            ReadScope("nobody", ()),
        )
        with _stores() as stores:
            for name, store in stores.items():
                rng = random.Random(3)
                store.write_many([_random_record(rng) for _ in range(60)])
                for scope in scopes:
                    for kinds in (None, ("note",), ("message", "note")):
                        with self.subTest(store=name, scope=scope, kinds=kinds):
                            expected = [
                                record.id for record in store.list()
                                if (scope is None or scope.allows(record))
                                and (kinds is None or record.kind in kinds)
                            ]
                            found, position, more = [], 0, True
                            while more:
                                ids, position, more = store.ids_after(
                                    position, scope=scope, kinds=kinds, limit=7,
                                )
                                self.assertLessEqual(len(ids), 7)
                                found.extend(ids)
                            self.assertEqual(found, expected)
                            self.assertEqual(store.ids_after(position), ([], position, False))

    def test_only_new_records_follow_a_position(self):
        with _stores() as stores:
            for name, store in stores.items():
                with self.subTest(store=name):
                    first = new_record(actor="a", kind="note", payload={})
                    second = new_record(actor="a", kind="note", payload={})
                    store.write(first)
                    ids, position, _ = store.ids_after(0)
                    self.assertEqual(ids, [first.id])
                    store.write(second)
                    self.assertEqual(store.ids_after(position)[0], [second.id])

    def test_read_many_keeps_the_order_and_skips_missing_ids(self):
        with _stores() as stores:
            for name, store in stores.items():
                with self.subTest(store=name):
                    records = [
                        new_record(actor="a", kind=KINDS[index % 3], payload={"n": index})
                        for index in range(6)
                    ]
                    store.write_many(records)
                    wanted = [records[4].id, "missing", records[0].id]
                    self.assertEqual(store.read_many(wanted), [records[4], records[0]])

    def test_bad_positions_are_rejected(self):
        with _stores() as stores:
            for name, store in stores.items():
                for position in (-1, True, "1"):
                    with self.subTest(store=name, position=position):
                        with self.assertRaises(ValueError):
                            store.ids_after(position)


class LocalViewTests(unittest.TestCase):
    def test_views_match_a_plain_filter_in_every_topology(self):
        """Views stay equal to a full filter while records and links change."""
        for mode in Topology:
            with _stores() as stores:
                for name, store in stores.items():
                    with self.subTest(mode=mode, store=name):
                        self._check_views(mode, store)

    def _check_views(self, mode, store):
        rng = random.Random(11)
        session = Session(
            store,
            topology=TopologyConfig(mode=mode),
            visibility={"a": ["b"], "b": [], "c": ["a", "b"]},
        )
        for step in range(25):
            store.write_many([_random_record(rng) for _ in range(rng.randrange(5))])
            if step % 6 == 5:
                peers = rng.sample(["b", "c", "hub"], rng.randrange(4))
                session._visibility = {**session._visibility, "a": peers}
            for agent in AGENTS:
                allowed = session._records_visible_to(agent, list(store.list()))
                self.assertEqual(_ids(session.visible_records(agent)), _ids(allowed))
                notes = [record for record in allowed if record.kind == "note"]
                self.assertEqual(
                    _ids(session.visible_records(agent, kind="note")), _ids(notes),
                )
                for last_n in (0, 1, 4):
                    self.assertEqual(
                        _ids(session.decision_context(agent, kinds="note", last_n=last_n)),
                        _ids(notes[-last_n:] if last_n else []),
                    )

    def test_a_refresh_reads_only_new_records(self):
        store = InMemorySharedData()
        session = Session(store)
        store.write_many([new_record(actor="a", kind="note", payload={}) for _ in range(30)])
        session.visible_records("a")
        loaded = []
        read_many = store.read_many
        store.read_many = lambda ids: loaded.extend(ids) or read_many(ids)
        fresh = new_record(actor="b", kind="note", payload={})
        store.write(fresh)
        session.visible_records("a")
        session.visible_records("b")
        self.assertEqual(loaded.count(fresh.id), 1)
        self.assertEqual(loaded, [fresh.id])

    def test_a_bounded_view_does_not_keep_old_records(self):
        store = InMemorySharedData()
        session = Session(store)
        for _ in range(40):
            store.write(new_record(actor="b", kind="note", payload={}))
            session.decision_context("a", last_n=5)
        self.assertEqual(len(session._views._pool), 5)

    def test_a_custom_store_without_positions_is_read_in_full(self):
        class OldStore:
            def __init__(self):
                self.records = []

            def write(self, record):
                self.records.append(record)

            def read(self, record_id):
                return next((item for item in self.records if item.id == record_id), None)

            def list(self):
                return list(self.records)

            def listen(self, kind, **_filters):
                return [item for item in self.records if item.kind == kind]

        store = OldStore()
        session = Session(store)
        hidden = new_record(actor="b", kind="note", payload={}, audience=["b"])
        shown = new_record(actor="b", kind="note", payload={})
        store.write(hidden)
        store.write(shown)
        self.assertEqual(session.visible_records("a"), [shown])
        self.assertEqual(session.decision_context("a", kinds="note", last_n=1), [shown])


class _Env:
    """Two agents that see a step counter."""

    agents = ["a", "b"]

    def __init__(self):
        self.count = 0

    def reset(self, **_kwargs):
        return {"a": 0, "b": 0}

    def step(self, _actions):
        self.count += 1
        seen = {agent: self.count for agent in self.agents}
        return {"observations": seen, "rewards": {}, "done": {}}


class GroupedWriteTests(unittest.TestCase):
    def test_one_step_is_one_write(self):
        store = InMemorySharedData()
        sizes = []
        write_many = store.write_many
        store.write_many = lambda records: sizes.append(len(records)) or write_many(records)
        session = Session(store, RunConfig(logging_level=2))
        env = session.wrap_env(_Env())
        env.reset()
        for agent in env.agents:
            session.record_decision(agent, 0, {"choice": {}, "message": "hi"}, 1)
        env.step({})
        # The visibility rules and two observations at reset, a decision with its message twice, then the step.
        self.assertEqual(sizes, [3, 2, 2, 5])

    def test_a_failed_step_stores_nothing(self):
        """A failure while the step is being recorded leaves no part of it behind."""
        with _stores() as stores:
            for name, store in stores.items():
                with self.subTest(store=name):
                    session = Session(store)
                    writer = session._record_writer
                    with self.assertRaises(RuntimeError), writer.grouped():
                        writer.on_addressed_observations(
                            observations={"a": 1}, round_id=1, env_actor="env",
                        )
                        raise RuntimeError("stopped")
                    self.assertEqual(list(store.list()), [])
                    writer.on_addressed_observations(
                        observations={"a": 1}, round_id=1, env_actor="env",
                    )
                    self.assertEqual(
                        [record.kind for record in store.list()], ["visibility", "observation"],
                    )

    def test_a_state_is_not_indexed_when_its_outcome_was_not_stored(self):
        store = InMemorySharedData()

        def refuse(_records):
            raise OSError("disk full")

        store.write_many = refuse
        session = Session(store)
        env = session.wrap_env(_Env())
        with self.assertRaises(OSError):
            env.step({})
        self.assertEqual(store._state_index, {})


if __name__ == "__main__":
    unittest.main()
