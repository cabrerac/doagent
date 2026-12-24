"""Tests for storing and reading the ids of shown records."""

import random
import unittest

from doagent.core import InMemorySharedData, PolicyRegistry, RunConfig, Session, new_record
from doagent.core._internal.record_writer import FULL_LIST_EVERY
from doagent.records import shown_ids
from doagent.records.shown import shown_changes


def _decision(record_id, **provenance):
    """Return a decision dict that stores the given provenance."""
    return {"id": record_id, "kind": "agent_update", "provenance": provenance}


class ShownChangesTests(unittest.TestCase):
    def test_changes_rebuild_the_exact_list_or_are_refused(self):
        """Random lists either rebuild in the same order or fall back to a full list."""
        rng = random.Random(7)
        names = [f"r{index}" for index in range(8)]
        used = 0
        for _ in range(3000):
            base = rng.choices(names, k=rng.randrange(8))
            current = rng.choice([
                base + rng.choices(names, k=rng.randrange(4)),
                base[rng.randrange(8):] + rng.choices(names, k=rng.randrange(4)),
                rng.choices(names, k=rng.randrange(8)),
            ])
            changes = shown_changes("d1", base, current)
            if changes is None:
                continue
            used += 1
            self.assertLess(len(changes["removed"]) + len(changes["added"]), len(current))
            by_id = {"d1": _decision("d1", derived_from=base)}
            rebuilt = shown_ids(_decision("d2", shown_changes=changes), by_id.get)
            self.assertEqual(rebuilt, current)
        self.assertGreater(used, 500)

    def test_a_full_list_wins_over_changes(self):
        record = _decision("d2", derived_from=["a"], shown_changes={"base": "missing"})
        self.assertEqual(shown_ids(record, {}.get), ["a"])

    def test_nothing_stored_is_none_and_an_empty_list_is_empty(self):
        self.assertIsNone(shown_ids(_decision("d1"), {}.get))
        self.assertIsNone(shown_ids({"id": "d1"}, {}.get))
        self.assertEqual(shown_ids(_decision("d1", derived_from=[]), {}.get), [])

    def test_missing_and_damaged_bases_are_reported(self):
        changed = _decision("d2", shown_changes={"base": "d1", "removed": [], "added": ["x"]})
        with self.assertRaises(KeyError):
            shown_ids(changed, {}.get)
        with self.assertRaises(ValueError):
            shown_ids(changed, {"d1": _decision("d1")}.get)
        with self.assertRaises(ValueError):
            shown_ids(changed, {"d1": _decision("d1", shown_changes=dict(base="d1"))}.get)
        with self.assertRaises(ValueError):
            shown_ids(_decision("d2", shown_changes={"added": ["x"]}), {}.get)


class RecordedShownIdsTests(unittest.TestCase):
    def _session(self, reads=None, level=2):
        """Return a session, its agent, and the ids each decision received."""
        session = Session(InMemorySharedData(), RunConfig(logging_level=level))
        session.wrap_env(object())
        received = []

        def decide(request):
            received.append([record["id"] for record in request["inputs"]["records"]])
            return {"choice": {"action": 0}}

        registry = PolicyRegistry()
        registry.register("watch", lambda params: decide)
        config = {"id": "a", "policy": {"name": "watch", "params": {}}}
        if reads:
            config["reads"] = reads
        return session, session.create_agents([config], registry)["a"], received

    def _run(self, session, agent, rounds):
        """Write two notes before each decision."""
        for round_id in range(1, rounds + 1):
            for index in range(2):
                session.shared_data.write(
                    new_record(actor="b", kind="note", payload={"n": [round_id, index]})
                )
            agent.decide(round_id=round_id)

    def test_every_decision_rebuilds_what_the_policy_received(self):
        for reads in (None, {"last_n": 5}, {"last_n": 1}, {"kinds": ["note"], "last_n": 7}):
            with self.subTest(reads=reads):
                session, agent, received = self._session(reads)
                self._run(session, agent, 120)
                decisions = session.inspect("agent_update")
                rebuilt = [shown_ids(item, session.shared_data.read) for item in decisions]
                self.assertEqual(rebuilt, received)

    def test_full_lists_return_at_a_fixed_interval(self):
        session, agent, _ = self._session()
        self._run(session, agent, 2 * FULL_LIST_EVERY + 1)
        full = [
            index for index, item in enumerate(session.inspect("agent_update"))
            if "derived_from" in item.provenance
        ]
        self.assertEqual(full, [0, FULL_LIST_EVERY, 2 * FULL_LIST_EVERY])

    def test_reads_limit_what_the_policy_receives(self):
        session, agent, received = self._session({"kinds": ["note"], "last_n": 3})
        self._run(session, agent, 4)
        notes = [record.id for record in session.inspect("note")]
        self.assertEqual(received[-1], notes[-3:])

    def test_bad_read_limits_are_rejected(self):
        for reads in ({"last_n": 0}, {"last_n": True}, {"kinds": "note"}, {"kinds": []}, {"size": 3}):
            with self.subTest(reads=reads), self.assertRaises(ValueError):
                self._session(reads)

    def test_a_repeat_gets_the_same_input_in_the_same_order(self):
        session, agent, received = self._session()
        self._run(session, agent, 10)
        decision = session.inspect("agent_update")[-1]
        original = list(received[-1])
        withheld = original[3]
        session.repeat_decision(agent, decision.id, withhold=[withheld])
        self.assertEqual(received[-2], original)
        self.assertEqual(received[-1], [item for item in original if item != withheld])


if __name__ == "__main__":
    unittest.main()
